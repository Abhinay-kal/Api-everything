"""`python -m api_everything` runs the same command line as `api-everything`."""

import sys

from api_everything.cli import main

if __name__ == "__main__":
    sys.exit(main())
