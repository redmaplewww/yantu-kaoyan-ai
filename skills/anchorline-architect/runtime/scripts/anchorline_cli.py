#!/usr/bin/env python3
"""Zero-install portable launcher for AnchorLine CLI across all AI coding agents."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANDIDATE_ROOTS = [
    HERE.parent,
    HERE.parent / "runtime",
]
for cand in CANDIDATE_ROOTS:
    if (cand / "anchorline" / "__init__.py").is_file() and str(cand) not in sys.path:
        sys.path.insert(0, str(cand))
        break

from anchorline.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
