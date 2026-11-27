"""Generate typed OpenAPI 3.1 operations for each loaded recipe."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from api_everything.recipe.params import Param
from api_everything.recipe.schema import Recipe

_JSON_TYPE_TO_SCHEMA: dict[str, str] = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "list": "array",
    "object": "object",
}

_SIMPLE_SEGMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\[\*\])?$")

RUN_META_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "recipe": {"type": "string"},
        "status": {"type": "integer"},
        "count": {"type": "integer"},
        "cached": {"type": "boolean"},
        "cache_age_seconds": {"type": "number"},
    },
    "required": ["recipe"],
    "additionalProperties": True,
}

ERROR_ENVELOPE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "error": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "message": {"type": "string"},
            },
            "required": ["code", "message"],
        },
        "meta": {"type": "object", "additionalProperties": True},
    },
    "required": ["error", "meta"],
}


def param_to_schema(spec: Param) -> dict[str, Any]:
    """Convert a recipe `Param` declaration to a JSON Schema dict."""
    schema: dict[str, Any] = {"type": spec.type}
    if spec.description:
        schema["description"] = spec.description
    if spec.default is not None:
        schema["default"] = spec.default
    if spec.type == "string":
        schema["maxLength"] = spec.max_length
        if spec.pattern is not None:
            schema["pattern"] = spec.pattern
    return schema


def _merge_object_property(
    obj: dict[str, Any], segments: list[str], leaf_schema: dict[str, Any]
) -> None:
    if not segments:
        return
    head, *tail = segments
    match = _SIMPLE_SEGMENT.match(head)
    if not match:
        return
    key, is_array = match.group(1), bool(match.group(2))
    props = obj.setdefault("properties", {})

    if not tail:
        if is_array:
            props[key] = {"type": "array", "items": leaf_schema or {"type": "object"}}
        elif leaf_schema:
            existing = props.get(key)
            has_items = (
                isinstance(existing, dict)
                and existing.get("type") == "array"
                and "items" in existing
            )
            if not has_items:
                props[key] = leaf_schema
        else:
            props.setdefault(key, {})
        return

    if is_array:
        arr = props.setdefault(key, {"type": "array", "items": {"type": "object"}})
        if arr.get("type") != "array":
            arr = {"type": "array", "items": {"type": "object"}}
            props[key] = arr
        items = arr.setdefault("items", {"type": "object"})
        if items.get("type") != "object":
            items = {"type": "object"}
            arr["items"] = items
        _merge_object_property(items, tail, leaf_schema)
    else:
        child = props.setdefault(key, {"type": "object"})
        if child.get("type") != "object":
            child = {"type": "object"}
            props[key] = child
        _merge_object_property(child, tail, leaf_schema)


def infer_data_schema(recipe: Recipe) -> dict[str, Any]:
    """Infer a best-effort JSON Schema for a recipe's `data` payload."""
    if recipe.extract:
        return {
            "type": "object",
            "properties": {
                key: {"type": "array", "description": f"Extracted via {path}"}
                for key, path in sorted(recipe.extract.items())
            },
            "required": sorted(recipe.extract),
        }

    root: dict[str, Any] = {"type": "object", "additionalProperties": True}
    for exp in recipe.check.expect:
        leaf = {"type": _JSON_TYPE_TO_SCHEMA[exp.type]} if exp.type else {}
        if exp.path == "$":
            if leaf:
                root.update(leaf)
            continue
        if not exp.path.startswith("$."):
            continue
        segments = exp.path[2:].split(".")
        _merge_object_property(root, segments, leaf)

    if recipe.collect == "all":
        return {"type": "array", "items": root}
    return root


def _operation_id(method: str, recipe_name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_]", "_", recipe_name)
    return f"run_{slug}_{method.lower()}"


def build_recipe_paths(recipes: Iterable[Recipe]) -> dict[str, dict[str, Any]]:
    """Build OpenAPI path items for every recipe under `/v1/run/{name}`."""
    paths: dict[str, dict[str, Any]] = {}
    for recipe in sorted(recipes, key=lambda r: r.name):
        path = f"/v1/run/{recipe.name}"
        tag = "recipes:experimental" if recipe.status == "experimental" else "recipes:stable"
        summary = recipe.description or f"Run {recipe.name}"

        query_params = [
            {
                "name": name,
                "in": "query",
                "required": spec.required and spec.default is None,
                "schema": param_to_schema(spec),
                **({"description": spec.description} if spec.description else {}),
            }
            for name, spec in recipe.params.items()
        ]

        data_schema = infer_data_schema(recipe)
        responses = {
            "200": {
                "description": "Captured JSON response",
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "properties": {
                                "data": data_schema,
                                "meta": {"$ref": "#/components/schemas/RunMeta"},
                            },
                            "required": ["data", "meta"],
                        }
                    }
                },
            },
            "400": {
                "description": "Invalid parameters",
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/ErrorEnvelope"}
                    }
                },
            },
        }

        common: dict[str, Any] = {
            "tags": [tag],
            "summary": summary,
            "description": (
                f"Session: `{recipe.session}` | Collect: `{recipe.collect}`"
                + (f" | Cache TTL: `{recipe.cache_ttl}s`" if recipe.cache_ttl else "")
            ),
            "deprecated": recipe.status == "experimental",
            "responses": responses,
        }

        get_op = {
            **common,
            "operationId": _operation_id("get", recipe.name),
            "parameters": query_params,
        }

        post_op: dict[str, Any] = {
            **common,
            "operationId": _operation_id("post", recipe.name),
        }
        if recipe.params:
            required_keys = [
                name
                for name, spec in recipe.params.items()
                if spec.required and spec.default is None
            ]
            post_op["requestBody"] = {
                "required": bool(required_keys),
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "properties": {
                                name: param_to_schema(spec)
                                for name, spec in recipe.params.items()
                            },
                            **({"required": required_keys} if required_keys else {}),
                        }
                    }
                },
            }

        paths[path] = {"get": get_op, "post": post_op}
    return paths


def enrich_openapi_schema(schema: dict[str, Any], recipes: Iterable[Recipe]) -> dict[str, Any]:
    """Attach shared schemas and per-recipe typed `/v1/run/{name}` operations."""
    components = schema.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    schemas["RunMeta"] = RUN_META_SCHEMA
    schemas["ErrorEnvelope"] = ERROR_ENVELOPE_SCHEMA

    paths = schema.setdefault("paths", {})
    paths.pop("/v1/run/{name}", None)
    paths.update(build_recipe_paths(recipes))
    return schema
