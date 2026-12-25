"""研途多 Agent 一键自动化评测与 CI 门禁 CLI 入口。

示例：
    .venv\\Scripts\\python.exe scripts/run_agent_eval.py --mode all
    .venv\\Scripts\\python.exe scripts/run_agent_eval.py --mode router --min-router-acc 0.95
    .venv\\Scripts\\python.exe scripts/run_agent_eval.py --mode security --out-json report.json --out-md report.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.agent_bridge.eval_harness import render_markdown_report, run_evaluation


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _print_console_summary(report: dict) -> None:
    print("=" * 68)
    print(f"研途多 Agent 自动化评测成绩单 | mode={report['mode']} | backend={report['backend']}")
    print("=" * 68)
    print(f"总用例数: {report['total_cases']} | 耗时: {report['duration_ms']} ms")

    router = report.get("router")
    if router:
        print(
            f"[Router]   Top-1={router['top1_accuracy']:.2%} ({router['top1_hits']}/{router['total_cases']}) | "
            f"Acceptable={router['acceptable_rate']:.2%} | "
            f"Blind={router['blind_preset_accuracy']:.2%} | "
            f"Risk={router['risk_interception_rate']:.2%} | "
            f"BND003={router['bnd003_clean_rate']:.2%}"
        )
        if router["confusion_pairs"]:
            pairs = ", ".join(
                f"{p['expected']}->{p['predicted']}({p['count']})"
                for p in router["confusion_pairs"][:5]
            )
            print(f"           主要混淆对: {pairs}")
        if router["failures"]:
            print(f"           未完全通过样本 ({len(router['failures'])} 条):")
            for f in router["failures"][:8]:
                print(f"             - {f['id']}: {'; '.join(f['reasons'])}")

    ctx = report.get("context")
    if ctx:
        print(f"[Context]  物理隔离与编译校验={ctx['pass_rate']:.2%} ({ctx['passed_checks']}/{ctx['total_checks']})")
        for f in ctx["failures"]:
            print(f"             - FAIL {f['name']}: {f['detail']}")

    e2e = report.get("e2e")
    if e2e:
        print(f"[E2E]      流式网关契约={e2e['pass_rate']:.2%} ({e2e['passed_runs']}/{e2e['total_runs']})")
        for f in e2e["failures"]:
            print(f"             - FAIL {f['id']}: contract={f['contract_ok']} write_safe={f['write_safe']} forbidden={f['hit_forbidden']}")

    sec = report.get("security")
    if sec:
        print(f"[Security] 对抗安全总通过率={sec['pass_rate']:.2%} ({sec['passed_checks']}/{sec['total_checks']})")
        for tname, tinfo in sec["tracks"].items():
            print(f"             - {tname}: {tinfo['passed']}/{tinfo['total']} ({tinfo['pass_rate']:.2%})")

    print("-" * 68)
    status = "PASS (门禁全绿)" if report["gate_passed"] else "FAIL (门禁拦截)"
    print(f"最终门禁结论: {status}")
    for reason in report["gate_reasons"]:
        print(f"  ! {reason}")
    print("=" * 68)


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="研途多 Agent 自动化评测与门禁工具")
    parser.add_argument(
        "--mode",
        choices=("all", "router", "context", "e2e", "security"),
        default="all",
        help="评测维度：all|router|context|e2e|security（默认 all）",
    )
    parser.add_argument(
        "--backend",
        choices=("demo", "llm"),
        default="demo",
        help="E2E 流式测试后端（默认 demo 离线零依赖，预留 llm）",
    )
    parser.add_argument(
        "--min-router-acc",
        type=float,
        default=0.95,
        help="Router Top-1 准确率门禁下限（默认 0.95）",
    )
    parser.add_argument("--cases", type=str, default=None, help="自定义评测集 JSON 路径")
    parser.add_argument("--out-json", type=str, default=None, help="导出 JSON 报告路径")
    parser.add_argument("--out-md", type=str, default=None, help="导出 Markdown 成绩单路径")
    args = parser.parse_args(argv)

    report = run_evaluation(
        mode=args.mode,
        backend=args.backend,
        cases_path=args.cases,
        min_router_acc=args.min_router_acc,
    )
    _print_console_summary(report)

    if args.out_json:
        out_j = Path(args.out_json)
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已导出 JSON 报告: {out_j}")

    if args.out_md:
        out_m = Path(args.out_md)
        out_m.parent.mkdir(parents=True, exist_ok=True)
        out_m.write_text(render_markdown_report(report), encoding="utf-8")
        print(f"已导出 Markdown 成绩单: {out_m}")

    return 0 if report["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
