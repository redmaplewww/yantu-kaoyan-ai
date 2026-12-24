#!/usr/bin/env python3
"""Background daemon entrypoint for the AnchorLine single-port local Web hub."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from anchorline.web_hub import DEFAULT_PORT, HUB_HOST, run_web_hub  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AnchorLine local Web hub (127.0.0.1 only)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Preferred port (0 = OS-assigned)")
    parser.add_argument("--host", default=HUB_HOST, choices=[HUB_HOST, "localhost"], help="Loopback host only")
    args = parser.parse_args(argv)
    return run_web_hub(port=int(args.port), host=args.host)


if __name__ == "__main__":
    raise SystemExit(main())
