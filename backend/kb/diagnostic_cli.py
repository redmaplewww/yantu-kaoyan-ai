"""自适应知识摸底引擎命令行演练与题库自检工具。

用法示例（默认全部在临时隔离目录运行，绝不污染仓库 data/）：
  python -m backend.kb.diagnostic_cli --mode validate-bank
  python -m backend.kb.diagnostic_cli --mode simulate --domain math2
  python -m backend.kb.diagnostic_cli --mode interactive --domain math2
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from typing import Any

from backend.kb.adaptive_diagnostic import (
    AdaptiveDiagnosticEngine,
    DiagnosticBank,
    DiagnosticError,
)


def _cmd_validate_bank() -> int:
    bank = DiagnosticBank.load()
    errors = bank.validate()
    summary = bank.list_domains_summary()
    print("== 摸底题库与前置知识图谱体检 ==")
    for row in summary:
        print(f"  - {row['domain']:<10} ({row['label']}): {row['node_count']} 个知识节点 / {row['item_count']} 道标定题")
    if errors:
        print("\n[FAIL] 发现配置问题：")
        for err in errors:
            print(f"  * {err}")
        return 1
    print("\n[PASS] 全部学科覆盖、前置图无环性、受控锚点与答案完整性均校验通过。")
    return 0


def _run_persona_simulation(engine: AdaptiveDiagnosticEngine, domain: str, persona: dict[str, Any]) -> dict[str, Any]:
    bank = engine.bank
    start = engine.start_session(
        user_id=persona["user_id"],
        domain=domain,
        self_level=persona.get("self_level", "standard"),
    )
    sid = start["session_id"]
    cur_q = start["question"]
    step = 0
    while cur_q is not None:
        step += 1
        raw_item = bank.items_by_id[cur_q["item_id"]]
        want_correct = persona["decide"](raw_item, step)
        if want_correct == "skip":
            res = engine.submit_answer(
                user_id=persona["user_id"], session_id=sid,
                item_id=cur_q["item_id"], skipped=True, elapsed_seconds=45,
            )
        elif want_correct:
            res = engine.submit_answer(
                user_id=persona["user_id"], session_id=sid,
                item_id=cur_q["item_id"], selected_option=raw_item["answer"],
                elapsed_seconds=50,
            )
        else:
            wrong_opt = next(
                (o["key"] for o in raw_item["options"] if o["key"] != raw_item["answer"]),
                "A",
            )
            res = engine.submit_answer(
                user_id=persona["user_id"], session_id=sid,
                item_id=cur_q["item_id"], selected_option=wrong_opt,
                elapsed_seconds=persona.get("wrong_seconds", 80),
            )
        cur_q = res.get("next_question")
        if res["status"] == "completed":
            report = res["report"]
            staging = engine.stage_weaknesses_to_ukb(
                user_id=persona["user_id"],
                session_id=sid,
                staging_status=persona.get("staging_status", "trial"),
            )
            return {"report": report, "staging": staging}
    raise RuntimeError("模拟会话异常中断")


def _cmd_simulate(domain: str) -> int:
    bank = DiagnosticBank.load()
    if domain not in bank.domains:
        print(f"[ERROR] 不支持的学科：{domain}，可选：{', '.join(bank.domains.keys())}")
        return 2

    personas = [
        {
            "name": "画像 A：零基础起步（前置概念薄弱，触发顺藤摸瓜）",
            "user_id": "sim_beginner",
            "self_level": "beginner",
            "staging_status": "trial",
            "wrong_seconds": 140,
            "decide": lambda item, step: (item["difficulty_level"] <= 1 and step >= 3),
        },
        {
            "name": "画像 B：基础扎实拔高型（连对自动升难）",
            "user_id": "sim_solid",
            "self_level": "solid",
            "staging_status": "candidate",
            "decide": lambda item, step: item["difficulty_level"] <= 4,
        },
        {
            "name": "画像 C：坦诚跳题保守型（遇到难题直接点先跳过）",
            "user_id": "sim_skipper",
            "self_level": "standard",
            "staging_status": "candidate",
            "decide": lambda item, step: "skip" if item["difficulty_level"] >= 3 else True,
        },
    ]

    with tempfile.TemporaryDirectory(prefix="yantu_diag_sim_") as tmp:
        engine = AdaptiveDiagnosticEngine(data_root=Path(tmp), bank=bank)
        print(f"== 自适应知识摸底多画像隔离演练（学科：{bank.domains[domain]['label']}）==")
        print(f"隔离目录：{tmp}（结束自动销毁，零污染仓库 data/）\n")

        for persona in personas:
            out = _run_persona_simulation(engine, domain, persona)
            rep = out["report"]
            stg = out["staging"]
            traj = " -> ".join(
                f"L{t['difficulty_level']}({'✓' if t['is_correct'] else ('跳过' if t['skipped'] else '✗')})"
                for t in rep["difficulty_trajectory"]
            )
            print(f"【{persona['name']}】")
            print(f"  题数 / 正确率 ：{rep['answered_count']} 题（正确 {rep['correct_count']}，跳过 {rep['skipped_count']}）")
            print(f"  难度演变轨迹  ：{traj}")
            print(f"  摸底参考定位  ：{rep['readiness_tier']}（参考分 {rep['estimated_score_100']}）")
            if rep["root_cause_chains"]:
                for ch in rep["root_cause_chains"]:
                    print(f"  前置根因链条  ：{ch['plain_path']}")
            if rep["study_order"]:
                top_steps = " → ".join(f"{s['node_title']}({s['role_label']})" for s in rep["study_order"][:3])
                print(f"  建议补漏顺序  ：{top_steps}")
            print(
                f"  个人库暂存    ：状态={stg['staging_status']} | 卡片={len(stg['staged_entries'])} | "
                f"缺口={len(stg['staged_gaps'])} | 公共库未动={stg['public_untouched']} | 审计链={stg['audit_chain_valid']}"
            )
            # 顺手校验主动拒绝直写 active
            try:
                engine.stage_weaknesses_to_ukb(
                    user_id=persona["user_id"],
                    session_id=rep["session_id"],
                    staging_status="active",
                    force=True,
                )
                print("  [FAIL] BND-002 守卫未拦截 active 写入！")
                return 1
            except DiagnosticError as exc:
                if exc.code != "BND_002_ACTIVE_FORBIDDEN":
                    print(f"  [FAIL] 非预期错误码：{exc.code}")
                    return 1
            print()

    print("[PASS] 全部画像演练与 BND-002 写安全验证通过。")
    return 0


def _cmd_interactive(domain: str, user_id: str, data_root: str | None) -> int:
    bank = DiagnosticBank.load()
    if domain not in bank.domains:
        print(f"不支持的学科：{domain}，可选：{', '.join(bank.domains.keys())}")
        return 2

    def _run(root_path: Path) -> int:
        engine = AdaptiveDiagnosticEngine(data_root=root_path, bank=bank)
        res = engine.start_session(user_id=user_id, domain=domain)
        sid = res["session_id"]
        print(f"\n欢迎体验研途自适应知识摸底（{res['domain_label']} · 共 5–8 题）")
        print("输入选项字母（如 A/B/C/D），输入 S 先跳过本题，输入 Q 提前查看当前报告。\n")
        q = res["question"]
        while q is not None:
            print(f"[第 {q['question_index']}/{q['max_questions']} 题 · {q['chapter']} · {q['difficulty_label']}]")
            if q.get("prompt_note"):
                print(f"提示：{q['prompt_note']}")
            print(q["stem"])
            for opt in q["options"]:
                print(f"  {opt['key']}. {opt['text']}")
            ans = input("你的选择 (A/B/C/D, S=跳过, Q=提前交卷): ").strip().upper()
            if ans == "Q":
                fin = engine.finish_early(user_id=user_id, session_id=sid)
                rep = fin["report"]
                break
            try:
                step = engine.submit_answer(
                    user_id=user_id,
                    session_id=sid,
                    item_id=q["item_id"],
                    selected_option=None if ans == "S" else ans,
                    skipped=(ans == "S"),
                )
            except DiagnosticError as exc:
                print(f"提示：{exc.detail}\n")
                continue
            fb = step["feedback"]
            print(f"-> {fb['verdict_text']}（正确答案：{fb['correct_option']}）")
            print(f"   解析：{fb['explanation']}\n")
            if step["status"] == "completed":
                rep = step["report"]
                break
            q = step["next_question"]

        print("== 你的摸底诊断结论 ==")
        print(f"定位：{rep['readiness_tier']}（参考分 {rep['estimated_score_100']}）")
        print(rep["headline_summary"])
        print(rep["stage_hint_note"])
        if rep["study_order"]:
            print("\n建议补漏顺序：")
            for s in rep["study_order"]:
                print(f"  {s['step']}. {s['node_title']}（{s['role_label']}）— {s['remedy_tip']}")
        choice = input("\n是否将以上薄弱点以待确认（trial）状态暂存到个人知识库？(y/N): ").strip().lower()
        if choice == "y":
            stg = engine.stage_weaknesses_to_ukb(user_id=user_id, session_id=sid, staging_status="trial")
            print(stg["note"])
        return 0

    if data_root:
        return _run(Path(data_root))
    with tempfile.TemporaryDirectory(prefix="yantu_diag_cli_") as tmp:
        return _run(Path(tmp))


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="研途 · 自适应知识摸底引擎命令行工具")
    parser.add_argument("--mode", choices=("validate-bank", "simulate", "interactive"), default="simulate")
    parser.add_argument("--domain", default="math2", help="学科域，如 math2 / math1 / math3 / eng2 / eng1 / politics / major_408")
    parser.add_argument("--user-id", default="u_demo")
    parser.add_argument("--data-root", default=None, help="可选自定义数据目录；默认使用临时隔离目录")
    args = parser.parse_args(argv)

    if args.mode == "validate-bank":
        return _cmd_validate_bank()
    if args.mode == "simulate":
        return _cmd_simulate(args.domain)
    return _cmd_interactive(args.domain, args.user_id, args.data_root)


if __name__ == "__main__":
    sys.exit(main())
