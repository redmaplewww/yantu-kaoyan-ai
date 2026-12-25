#!/usr/bin/env python3
"""Zero-dependency bootstrap, health check, and AnchorLine workbench launcher for Yantu."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANCHORLINE_SCRIPTS = ROOT / "skills" / "anchorline-architect" / "runtime" / "scripts"
ANCHORLINE_CLI = ANCHORLINE_SCRIPTS / "anchorline_cli.py"
ANCHORLINE_HUB = ANCHORLINE_SCRIPTS / "run_web_hub.py"
ANCHORLINE_HUD = ANCHORLINE_SCRIPTS / "run_corner_hud.py"

REQUIRED_SKILLS = [
    "anchorline-architect",
    "anchorline-governor",
    "kaoyan-tutor-protocol",
    "clean-ui-copy",
    "modern-web-guidance",
    "agy-dev-discipline",
    "tri-track-qa",
    "clean-yourself",
]

CONFIG_JSON_FILES = [
    ".agents/skills.json",
    ".zcode/config.json",
    ".mcp.json",
    "zcode-plugin/.zcode-plugin/plugin.json",
]


def _run(cmd: list[str], cwd: Path = ROOT) -> int:
    print(f"$ {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=str(cwd), shell=False)
    return proc.returncode


def _pnpm_cmd() -> str | None:
    if sys.platform == "win32":
        return shutil.which("pnpm.cmd") or shutil.which("pnpm")
    return shutil.which("pnpm")


def do_check() -> int:
    failures: list[str] = []
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info < (3, 10):
        failures.append(f"Python >= 3.10 required, got {py_ver}")
    else:
        print(f"[OK] Python {py_ver}")

    for mod in ("fastapi", "uvicorn", "pydantic", "multipart", "pytest", "httpx"):
        try:
            __import__(mod)
            print(f"[OK] Python package: {mod}")
        except ImportError:
            failures.append(f"Missing Python package: {mod} (run --install)")

    node = shutil.which("node")
    pnpm = _pnpm_cmd()
    print(f"[{'OK' if node else 'WARN'}] node: {node or 'not found'}")
    print(f"[{'OK' if pnpm else 'WARN'}] pnpm: {pnpm or 'not found'}")

    for sname in REQUIRED_SKILLS:
        sfile = ROOT / "skills" / sname / "SKILL.md"
        if sfile.is_file():
            print(f"[OK] Skill bundled: skills/{sname}/SKILL.md")
        else:
            failures.append(f"Missing bundled skill: {sfile}")

    for rel in CONFIG_JSON_FILES:
        fp = ROOT / rel
        if not fp.is_file():
            failures.append(f"Missing config file: {rel}")
            continue
        try:
            json.loads(fp.read_text(encoding="utf-8"))
            print(f"[OK] Valid JSON config: {rel}")
        except Exception as exc:
            failures.append(f"Invalid JSON in {rel}: {exc}")

    if ANCHORLINE_CLI.is_file():
        rc = _run([sys.executable, str(ANCHORLINE_CLI), "--root", str(ROOT), "check", "--strict"])
        if rc != 0:
            failures.append(f"AnchorLine check --strict failed with exit code {rc}")
        else:
            print("[OK] AnchorLine baseline check --strict passed")
    else:
        failures.append(f"Missing bundled AnchorLine CLI: {ANCHORLINE_CLI}")

    if failures:
        print("\nCheck failed:")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("\nAll checks passed. Ready to develop!")
    return 0


def do_install() -> int:
    rc = _run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
    if rc != 0:
        return rc
    pnpm = _pnpm_cmd()
    if pnpm:
        rc = _run([pnpm, "--dir", "frontend", "install"])
        if rc != 0:
            return rc
        rc = _run([pnpm, "--dir", "frontend", "run", "build"])
        if rc != 0:
            return rc
    else:
        print("[WARN] pnpm not found; skipping frontend install/build.")

    if ANCHORLINE_CLI.is_file():
        rc = _run([sys.executable, str(ANCHORLINE_CLI), "--root", str(ROOT), "render"])
        if rc != 0:
            return rc
    return 0


def do_install_hooks() -> int:
    rc1 = _run([sys.executable, str(ANCHORLINE_CLI), "install-plugin", "--target", "default"])
    rc2 = _run([sys.executable, str(ANCHORLINE_CLI), "install-zcode-hooks", "--scope", "user"])
    return rc1 or rc2


def do_workbench() -> int:
    return _run([sys.executable, str(ANCHORLINE_HUB), "--root", str(ROOT), "--open"])


def do_hud() -> int:
    return _run([sys.executable, str(ANCHORLINE_HUD), "--root", str(ROOT)])


def main() -> int:
    parser = argparse.ArgumentParser(description="Yantu dev bootstrap & AnchorLine workbench helper")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Verify runtime, skills, configs, and baseline (default)")
    group.add_argument("--install", action="store_true", help="Install backend/frontend deps, build SPA, render WORKBENCH.html")
    group.add_argument("--install-hooks", action="store_true", help="Install AnchorLine plugin and ZCode anti-drift hooks globally")
    group.add_argument("--workbench", action="store_true", help="Launch online AnchorLine 3-view baseline workbench (127.0.0.1:18920)")
    group.add_argument("--hud", action="store_true", help="Launch desktop AnchorLine Corner HUD")
    args = parser.parse_args()

    if args.install:
        return do_install()
    if args.install_hooks:
        return do_install_hooks()
    if args.workbench:
        return do_workbench()
    if args.hud:
        return do_hud()
    return do_check()


if __name__ == "__main__":
    raise SystemExit(main())
