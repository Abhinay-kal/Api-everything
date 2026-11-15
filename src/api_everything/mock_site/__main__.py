"""Run the mock site by hand: `python -m api_everything.mock_site`."""

import uvicorn

from api_everything.mock_site import create_app

if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=8799)
