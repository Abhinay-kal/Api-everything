"""3-line quickstart using the thin Python Client against a running `api-everything serve`."""

from api_everything import Client

with Client("http://127.0.0.1:8750") as client:
    data = client.run("hackernews.search", q="playwright")
    print(data["hits"][0]["title"])
