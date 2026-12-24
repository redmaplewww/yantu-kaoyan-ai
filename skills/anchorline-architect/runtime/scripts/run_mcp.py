#!/usr/bin/env python3
"""Zero-install portable launcher for AnchorLine Stdio MCP Server."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from anchorline.mcp_server import run_stdio_server  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run_stdio_server())
