# 研途（Yantu）跨 Agent 开发宪章与配置索引

本仓库同时内置 **AnchorLine 最高基线与三视角工作台便携运行时**、**8 个必备 Skills**（`skills/`）与 **2 个零依赖 stdio MCP 服务**（`kaoyan_kb` / `anchorline`）。在 Antigravity、开源 ZCode、Claude Code 或 Codex 中打开本仓库时，应自动加载本文件与 `.agents/skills.json` / `.zcode/config.json` / `.mcp.json`。

---

## 1. AnchorLine 最高基线纪律（强制）

1. **先认领焦点再动源码**：修改受管源码前调用 `baseline_set_focus` 认领最小必要节点；严禁造未归属 `CD-*` 的孤儿文件。
2. **禁手改基线、禁直读大快照**：严禁手改 `.anchorline/baseline.json`；严禁直接读取 `.anchorline/WORKBENCH.html`。
3. **禁暗改锁定契约**：已锁定的 `PRD-*` / `FN-*` / `WF-*` / `PRM-*` / `BND-*` 及 `product_design_philosophy` 变更须走 `PAMD-*` 待审单（或获用户当场明确授权走 `AMD-*`）。
4. **完工过 8 关门禁**：实测后记录三轨证据 `EVD-*`，并用仓库内置 CLI 验证 `8/8 PASS`：
   ```bash
   python skills/anchorline-architect/runtime/scripts/anchorline_cli.py --root . check --strict
   ```

---

## 2. 项目不可妥协架构红线

- **无向量切片 RAG（`BND-001`）**：禁止引入 Embedding / 向量数据库切片检索；一切知识召回走 UKB `K0–K4` 卡片与四槽位 `ContextCompiler`。
- **写安全与强溯源（`BND-002`）**：自动进化写入仅允许 `trial / candidate / quarantined`，严禁直写 `active`；`admission_yearly_facts.source_ref` 强制非空。
- **双盲防剧透**：模考严格模式必传 `blind_preset="mock_exam_strict"`，服务端 `CategoryGuard` 物理屏蔽真题/考纲/模板/病灶大类。
- **文案去 AI 味（`BND-003`）**：考生端界面遵守 `skills/clean-ui-copy/SKILL.md`，零全大写英文眉标、零版本后缀、零假 KPI、零工程黑话。
- **可配置软阈值（`BND-004`）**：`config/advisory_thresholds.json` 中的经验参数仅作温和提醒，禁止硬编码为死锁阻断。

---

## 3. 内置 Skills 与 MCP 路由速查

| 场景 | 使用 Skill / 工具 | 路径 |
| :--- | :--- | :--- |
| 建基线、定界、启动三视角基线工作台 | `anchorline-architect` | `skills/anchorline-architect/` |
| 日常改码审计、漂移排障、`PAMD-*` / `AMD-*` | `anchorline-governor` | `skills/anchorline-governor/` |
| 考研各科辅导、双盲协议、ZCode 子代理 | `kaoyan-tutor-protocol` | `skills/kaoyan-tutor-protocol/` |
| 前端页面与文案去 AI 味 | `clean-ui-copy` | `skills/clean-ui-copy/` |
| 现代 HTML/CSS/JS 标准实践 | `modern-web-guidance` | `skills/modern-web-guidance/` |
| 需求确认、成对开发/测试规格与三证验收 | `agy-dev-discipline` | `skills/agy-dev-discipline/` |
| 交付前代码/功能/产品三轨轻量 QA | `tri-track-qa` | `skills/tri-track-qa/` |
| 多 Agent Token 审计与防轮询效率 | `clean-yourself` | `skills/clean-yourself/` |
| 知识库与画像 MCP | `kaoyan_kb` | `backend/mcp_server/kaoyan_mcp.py` |
| 基线治理与工作台 MCP | `anchorline` | `skills/anchorline-architect/runtime/scripts/run_mcp.py` |

---

## 4. 常用一键命令

```bash
# 环境与配置全检（含内置 AnchorLine check --strict）
python scripts/bootstrap_dev.py --check

# 一键安装前后端依赖、构建前端并渲染本地 .anchorline/WORKBENCH.html
python scripts/bootstrap_dev.py --install

# 启动在线可写回 AnchorLine 三视角基线工作台 (http://127.0.0.1:18920)
python scripts/bootstrap_dev.py --workbench

# 启动桌面 Corner HUD
python scripts/bootstrap_dev.py --hud

# 跑全量后端/UKB/MCP 回归测试
python -m pytest tests -q --tb=short
```
