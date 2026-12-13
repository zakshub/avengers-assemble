"""Module execution entry point (`python3 -m avengers`)."""

from __future__ import annotations

import sys

from avengers.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
