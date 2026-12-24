#!/usr/bin/env python3
"""Launch the AnchorLine corner HUD daemon (Qt preferred, Tk fallback)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from anchorline.corner_hud import run_corner_hud  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the AnchorLine corner HUD")
    parser.add_argument("--root", default=None, help="project root to display")
    return run_corner_hud(parser.parse_args(argv).root)


if __name__ == "__main__":
    raise SystemExit(main())
