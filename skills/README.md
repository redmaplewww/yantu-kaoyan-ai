# 内置必备 Skills 与 AnchorLine 基线工作台索引

本目录直接内置「研途」开发、治理、前端规范、质量验收与多 Agent 协同所需的 **8 个必备 Skills** 及 **AnchorLine 零依赖三视角基线工作台便携运行时**。通过仓库根目录的 `.agents/skills.json`、`.zcode/config.json`、`.mcp.json` 与 `AGENTS.md`，克隆仓库后即可在 Antigravity、开源 ZCode、Claude Code 与通用 MCP 宿主中开箱即用。

---

## 必备 Skills 清单

| 目录 | 职责 | 触发时机 | 上游官方地址 |
| :--- | :--- | :--- | :--- |
| [anchorline-architect/](./anchorline-architect/SKILL.md) | 最高基线建图、三维定界与 **AnchorLine 零依赖便携运行时**（三视角工作台 / `WORKBENCH.html` / `Corner HUD` / MCP） | 初始化基线、架构定界、启动三视角工作台 | https://github.com/redmaplewww/anchorline |
| [anchorline-governor/](./anchorline-governor/SKILL.md) | 日常开发焦点认领、改动漂移审计、`PAMD-*` → `AMD-*` 审批与 8 关门禁治理（复用 `anchorline-architect/runtime`） | 任何代码修改、Code Review、工作流/提示词排障 | https://github.com/redmaplewww/anchorline |
| [kaoyan-tutor-protocol/](./kaoyan-tutor-protocol/SKILL.md) | 本项目专属考研多智能体辅导协议（双盲防剧透、考情强溯源、禁直写 `active`） | 解答考研各科问题或编排 ZCode 子代理 | 仓库内置（同步自 `zcode-plugin/`） |
| [clean-ui-copy/](./clean-ui-copy/SKILL.md) | 前端文案去 AI 味铁律（零英文眉标、零版本徽章、零假 KPI、零工程黑话） | 编写或审阅任何前端页面、HTML 预览或 UI 规格 | 仓库内置 |
| [modern-web-guidance/](./modern-web-guidance/SKILL.md) | 现代 Web（HTML/CSS/客户端 JS）最佳实践在线检索工作流 | 任何前端样式、主题、对话框、表格或无障碍改动 | https://www.npmjs.com/package/modern-web-guidance |
| [agy-dev-discipline/](./agy-dev-discipline/SKILL.md) | 主控架构师确认纪律、成对开发/测试规格与三证验收流程 | 启动功能开发、派发执行器或审批方案前 | 仓库内置 |
| [tri-track-qa/](./tri-track-qa/SKILL.md) | 轻量三轨验收（代码轨 / 功能轨 / 产品轨） | 交付前 QA、回归与视觉走查 | 仓库内置 |
| [clean-yourself/](./clean-yourself/SKILL.md) | 多 Agent Token 审计、防轮询与瘦输出效率规范 | 控制上下文水位、审计多 Agent 会话开销 | https://github.com/redmaplewww/clean-yourself |

---

## AnchorLine 三视角基线工作台（零额外安装）

克隆仓库后，直接使用仓库内置便携运行时（或运行 `python scripts/bootstrap_dev.py --workbench`）：

```powershell
# 1. 生成离线单文件三视角只读快照 .anchorline/WORKBENCH.html 并执行 8 关严检
python skills/anchorline-architect/runtime/scripts/anchorline_cli.py --root . render
python skills/anchorline-architect/runtime/scripts/anchorline_cli.py --root . check --strict

# 2. 启动在线可写回三视角基线总台（http://127.0.0.1:18920）
python skills/anchorline-architect/runtime/scripts/run_web_hub.py --root . --open

# 3. 启动桌面多会话跟随 Corner HUD
python skills/anchorline-architect/runtime/scripts/run_corner_hud.py --root .

# 4. 可选：将 AnchorLine 插件与 ZCode 四事件防漂移钩子挂载到本机全局
python skills/anchorline-architect/runtime/scripts/anchorline_cli.py install-plugin --target default
python skills/anchorline-architect/runtime/scripts/anchorline_cli.py install-zcode-hooks --scope user
```

> 说明：`skills/anchorline-governor/runtime/scripts/` 下的 4 个脚本是轻量转发器，共享 `skills/anchorline-architect/runtime/` 单份核心代码，避免仓库冗余膨胀。
