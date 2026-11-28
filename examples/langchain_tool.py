"""Use an Api-everything recipe as a LangChain `@tool` (zero LLM scraping tokens)."""

from langchain_core.tools import tool

from api_everything import Client

_client = Client("http://127.0.0.1:8750")


@tool
def search_hackernews(query: str) -> list[dict]:
    """Search Hacker News stories via Api-everything's hackernews.search recipe."""
    data = _client.run("hackernews.search", q=query)
    return data.get("hits", [])[:5]
