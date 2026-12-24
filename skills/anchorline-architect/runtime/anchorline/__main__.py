"""Entrypoint for `python -m anchorline`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
