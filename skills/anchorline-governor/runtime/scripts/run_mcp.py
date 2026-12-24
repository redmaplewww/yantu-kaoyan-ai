#!/usr/bin/env python3
"""Thin forwarder sharing the single bundled AnchorLine runtime in skills/anchorline-architect."""

from __future__ import annotations

import sys
from pathlib import Path

SHARED_RUNTIME = Path(__file__).resolve().parents[3] / "anchorline-architect" / "runtime"
if str(SHARED_RUNTIME) not in sys.path:
    sys.path.insert(0, str(SHARED_RUNTIME))

from anchorline.mcp_server import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
