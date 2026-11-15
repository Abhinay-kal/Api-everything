"""Run the mock site by hand: `python -m api_everything.mock_site`.

It listens on 127.0.0.1:8799, or on the port in the MOCK_SITE_PORT environment variable.
"""

import os

import uvicorn

from api_everything.mock_site import create_app

if __name__ == "__main__":
    uvicorn.run(
        create_app(),
        host="127.0.0.1",
        port=int(os.environ.get("MOCK_SITE_PORT", "8799")),
        log_level="warning",
    )
