"""Api-everything: serve a website's own internal JSON as an API."""

from api_everything.client import AsyncClient, Client, ClientError

__version__ = "0.7.0"
__all__ = ["AsyncClient", "Client", "ClientError", "__version__"]
