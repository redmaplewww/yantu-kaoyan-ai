# 测试文档：考研辅导 AI 双核框架与 ZCode 多 Agent 接入骨架

## 0. 元信息

- **对应开发文档**：`./dev-spec.md`
- **日期 / 版本**：`2026-12-24 / v1.0`
- **测试隔离红线**：所有测试必须通过 `tmp_path` 或临时目录覆写 `KAOYAN_DATA_ROOT`，严禁污染 `<PROJECT_ROOT>\data\` 或外部目录 `UKB v3.1 上游参考实现`、`<ZCODE_UPSTREAM_REPO>`。

---

## 1. 需求 ↔ 用例追溯矩阵（REQ ↔ TC）

| 用例 | 映射需求 | 测试层级 | 验证内容与通过判据 |
| :--- | :--- | :--- | :--- |
| `TC-01` | `REQ-01` | 单元 | 校验 `kaoyan_domain_pack.json` 与 `advisory_thresholds.json` 结构完整性（6 大类、4 盲测预设、14 域、8 条件键、9 源、16 概念簇、12 锚点且每条 `disqualifier` 非空、`role_slots >= 2`） |
| `TC-02` | `REQ-02` | 单元/负向 | 校验 `app_schema.sql` 精确建出 26 张表且开启 `foreign_keys`/`WAL`；**负向**：插入空 `source_ref` 或非法 `source_tier` 的 `admission_yearly_facts` 必抛 `sqlite3.IntegrityError` |
| `TC-03` | `REQ-03` | 单元/负向 | 校验 UKB 核心表与 4 张旁路表完整；**负向**：自动写入 `status='active'` 抛 `INVALID_STATUS`；写入含 `sk-...` 文本抛 `BLIND_OR_SECRET_LEAK`；重复键命中 `active` 条目时原修订不增且 `intake(state='queued')`、`protected_active=True`；`audit_log` 哈希链连续 |
| `TC-04` | `REQ-04` | 单元/负向 | 跨措辞盲区合并（两条不同题面均涉及“未讨论分母为零”自动合并进同一 `@math_domain_bound` gap 且 `hit_count == 2`）；`evolve_knowledge` 写入解法后自动推进 `resolved`；`5A` 满 3 轮晋升 `active`、失败即 `revoked`；L3 桥双域点火晋升 `active`；**负向**：无关查询（如“今天食堂吃什么”）调用 `consult_bridges` 返回 `[]` |
| `TC-05` | `REQ-05` | 集成/负向 | `KaoyanUkbFacade` 联邦读取 `Public`（只读）+ `Personal`（读写）；`mock_exam_strict` 下读取 `exams` 大类返回 `OUT_OF_BLIND_SCOPE`；`exam_cycle=2027` 默认过滤掉 `2024` 过期政策条目；`build_hierarchy()` 生成 `00-categories.md` 与 `manifest.json`（`errors == []`） |
| `TC-06` | `REQ-06` | 集成/负向 | `compile_context()` 输出四槽位且 `context_hash` 稳定确定；`mock_exam_strict` 下 `slot2` 与 `slot4` 不含 `exams`/`syllabus`/`templates`/`memory` 内容 |
| `TC-07` | `REQ-07` | 单元/负向 | `DemoRuleAdapter` 流式产出完整事件链含整块 `latex_block`；`ZCodeOpenSourceAdapter.build_launch_spec()` 使用参数数组、`shell=False`、隔离 `ZCODE_DATA_BASE_DIR` 与 `--output-format stream-json`；`parse_stream_json_line()` 正确提取文本与 `sessionId/traceId`；**负向**：未配置 CLI 路径执行调用返回明确 `error` 事件而非假成功 |
| `TC-08` | `REQ-08` | 真实子进程 E2E | 启动真实子进程 `py -3.10 -I backend/mcp_server/kaoyan_mcp.py`，通过 stdin/stdout 发送 JSON-RPC 2.0 `initialize` → `tools/list` → `tools/call(kaoyan_consult_kb)` 与 `tools/call(kaoyan_stage_evolution)` 均返回合法响应；盲测越界 `kaoyan_read_kb` 返回 `OUT_OF_BLIND_SCOPE`；校验 `zcode-plugin/.zcode-plugin/plugin.json` JSON 合法且包含 `skills` 路径 |
| `TC-09` | `REQ-09` | 集成/API | 使用 FastAPI `TestClient` 实测 `/api/health`, `/api/dashboard`, `/api/schools`, `/api/macro/plan`, `/api/math/workspace`, `/api/english/workspace`, `/api/pol-major/workspace`, `/api/exam-reexam/workspace`, `/api/ukb/glassbox`, `/api/agent/status` 均返回 `200` 与非空种子数据；实测 `POST /api/agent/stream` 返回 `text/event-stream` 且包含 `meta` / `latex_block` / `done` |
| `TC-10` | `REQ-10` | 构建/静态检查 | `pnpm.cmd --dir frontend run build` 退出码 `0` 生成 `frontend/dist/index.html`；TypeScript `tsc --noEmit` 退出码 `0`；静态检查 `frontend/src/` 无 `SECTION 0` / `V3.1` / `COGNITIVE RUNTIME` 等禁用 AI 味眉标与死占位文案 |

---

## 2. 必跑验证命令清单

```powershell
# 1. 全量 Python 测试套件（覆盖 TC-01..TC-09）
py -3.10 -m pytest tests -q --tb=short

# 2. 语法编译检查
py -3.10 -m compileall -q backend

# 3. 前端类型检查与生产构建（覆盖 TC-10）
pnpm.cmd --dir frontend run build
```

---

## 3. 反作弊与汇报要求

- 禁止使用 `pytest.mark.skip`、注释断言或 mock 掉核心数据库/MCP 子进程制造假通过；
- 最终汇报需逐条给出 `REQ-01..10` 落点、`TC-01..10` 实跑退出码与原始测试统计输出。
