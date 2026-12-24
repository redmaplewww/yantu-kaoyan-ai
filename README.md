# 研途（Yantu）

覆盖考研全流程的**无 RAG 双核知识库（UKB v3.1 适配）+ 书院纸感 11 工作台全闭环 + 10 角色多 Agent 三通道引擎（本地专家 / 大模型直连 / 开源 ZCode）**。

面向考研备考全周期（择校定专、宏观规划、日常五维打分与成长曲线、数/英/政/专业课四科提分闭环、双盲全真模考、考后复试与调剂），以确定性四槽位上下文编译取代传统的向量切片 RAG，以双实例 UKB 联邦挂载与 `5A+5B` 三轮验证实现个人认知受控自进化。

---

## 核心架构

```mermaid
flowchart LR
  UI["React 18 前端书桌<br/>5 分组 · 11 工作台 · 全闭环交互"] --> API["FastAPI 服务<br/>全量 REST + SSE + DOCX 导出"]
  API --> APPDB["app_state.sqlite<br/>26 张业务状态表"]
  API --> CC["四槽位确定性上下文编译器<br/>Zero-RAG ContextCompiler"]
  CC --> PUB["Public UKB（只读联邦）<br/>考纲 / 真题 / 规则"]
  CC --> PER["Personal UKB（每生读写）<br/>错因 / 盲区 / 原理桥"]
  API --> GW["AgentGateway（三通道）"]
  GW --> DEMO["DemoRuleAdapter<br/>（10 角色本地专家引擎）"]
  GW --> LLM["OpenAICompatibleAdapter<br/>（KAOYAN_LLM_API_KEY）"]
  GW --> ZCODE["ZCodeOpenSourceAdapter<br/>（KAOYAN_AGENT_BACKEND=zcode）"]
  ZCODE --> MCP["stdio MCP Server<br/>kaoyan_mcp.py（4 工具）"]
  MCP --> PUB
  MCP --> PER
```

### 核心设计铁律

1. **无向量切片 RAG**：全部检索经由 UKB `K0–K4` 卡片、考纲编号、图谱关系与四槽位 `ContextCompiler` 确定性装配。
2. **双核分层存储**：高频交易流水（FSRS 背词、任务签到、番茄钟、五维打分、SQL 择校筛选）落 `app_state.sqlite`；知识卡片、道/术/戒三柱、跨措辞盲区与 L3 跨域原理桥落双实例 UKB。
3. **写安全与防幻觉**：考情数据强制非空 `source_ref`（数据库级 `CHECK` 约束）；自动进化严禁直写 `active`，仅允许写入 `trial / candidate / quarantined` 并经 3 轮验证晋升。
4. **双盲防剧透**：通过 `CategoryGuard` 预设（`normal_study` / `socratic_hint` / `feynman_challenger` / `mock_exam_strict`）在服务端物理隔离真题、模板与病灶大类。
5. **配置化建议阈值**：阶段考核参考分、止损时长、五维权重与晋升轮数集中于 `config/advisory_thresholds.json`，默认仅作提醒，不作死锁式硬阻断。

---

## 工作台矩阵（5 分组 · 11 工作台 · 49 二级页签）

| 分组 | 工作台 | 核心二级模块 |
| :--- | :--- | :--- |
| 日常与个人 | **今日书桌** | 今日排程与打卡、SVG 番茄专注表盘、五维能力雷达与成长折线图、晚间复盘时间线与心晴急救箱 |
| 日常与个人 | **个人资料** | 三维考生画像、志愿目标与防囤积主线书单、备考场景模式与建议阈值、JSON 备份导出与反馈 |
| 宏观规划 | **择校与规划** | 专业方向诊断、强溯源择校漏斗与并排 PK 台、四节点动态校准、四阶段规划与微习惯、考务日历时间轴 |
| 四科工坊 | **数学工坊** | 5 套考纲分段切换（数一/二/三/396/199）、分层知识点讲解、错题断点诊所（三振圆点）、三阶变式题、费曼追问台、考纲热力矩阵、计算力热身与导出 |
| 四科工坊 | **英语工坊** | 英一/英二切换、立体宣纸单词翻卡台、长难句骨架示范与待读导入、四步翻译、写作习惯批改、意群视读推进器、模拟与 7 类资料 |
| 四科工坊 | **政治工坊** | 五科图谱与史纲时间轴、政治微习惯、多选 A/B 双轨排雷、年度时政热点映射、分析题三阶抽背 |
| 四科工坊 | **专业课工坊** | 统考/自命题模式与 4 种参考书编译、章节知识树、目标校真题考频、文理双轨错题/论述/代码、跨考护航 |
| 实战与考后 | **全真模考舱** | 两天四科连考日程与记录、耗时热力诊断、考前 14 天极简冲刺清单 |
| 实战与考后 | **复试与调剂** | 考后三档估分、复试简历与导师 50 问、英文口语陪练、调剂硬门槛交互自查器 |
| 知识库与底座 | **知识库中心** | 双库四级浏览、手动建卡与文档编译、道/术/戒生长图谱与跨域原理桥、试用验证队列与四槽盲测沙盒 |
| 知识库与底座 | **AI 认知与接入** | AI 脑中的我（活跃盲区与规则管理）、10 大开源 ZCode 角色插槽、安全护栏与公共待审队列 |

---

## 快速启动

```powershell
# 1. 一键安装前后端依赖、构建前端并渲染本地三视角基线快照 .anchorline/WORKBENCH.html
python scripts/bootstrap_dev.py --install

# 2. 环境、内置 Skills、配置 JSON 与 AnchorLine 基线全检（8/8 PASS）
python scripts/bootstrap_dev.py --check

# 3. 启动全栈服务（首次启动自动在 data/ 初始化演示库与双实例 UKB）
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8080 --reload
```

访问 `http://127.0.0.1:8080` 即可使用（FastAPI 自动托管 `frontend/dist/` 与 `/api/*`）。Windows 多版本 Python 环境下可使用 `py -3.10` 替代 `python`。

---

## 内置 Skills、AnchorLine 三视角基线工作台与多宿主自动配置

本仓库已直接内置全部必备 Skills 与零依赖基线工作台运行时（见 [skills/README.md](./skills/README.md)），并配齐多宿主自动发现文件：

- **`.agents/skills.json`**：Antigravity 自动加载 `skills/`
- **`.zcode/config.json`**：开源 ZCode 自动挂载 `skills/`、`zcode-plugin/` 与 `kaoyan_kb` / `anchorline` 两大 stdio MCP 服务
- **`.mcp.json`**：Claude Code / Cursor / 通用 MCP 宿主标准配置
- **[AGENTS.md](./AGENTS.md)**：跨 Agent 统一开发宪章与基线红线

| 内置 Skill | 用途 | 上游来源 |
| :--- | :--- | :--- |
| `skills/anchorline-architect/` | 基线建图、三维定界与零依赖三视角工作台运行时 | https://github.com/redmaplewww/anchorline |
| `skills/anchorline-governor/` | 日常开发漂移审计、`PAMD-*` 审批与 8 关门禁治理 | https://github.com/redmaplewww/anchorline |
| `skills/kaoyan-tutor-protocol/` | 考研多智能体双盲防剧透与考情强溯源协议 | 仓库内置（同步自 `zcode-plugin/`） |
| `skills/clean-ui-copy/` | 前端文案去 AI 味规范 | 仓库内置 |
| `skills/modern-web-guidance/` | 现代 HTML/CSS/JS 最佳实践检索 | https://www.npmjs.com/package/modern-web-guidance |
| `skills/agy-dev-discipline/` | 需求确认、成对规格与三证验收流程 | 仓库内置 |
| `skills/tri-track-qa/` | 代码/功能/产品三轨轻量 QA | 仓库内置 |
| `skills/clean-yourself/` | 多 Agent Token 效率审计与防轮询纪律 | https://github.com/redmaplewww/clean-yourself |

### 启动 AnchorLine 三视角基线工作台（无需额外安装）

```powershell
# 在线可写回三视角基线总台（http://127.0.0.1:18920）
python scripts/bootstrap_dev.py --workbench

# 桌面多会话跟随 Corner HUD
python scripts/bootstrap_dev.py --hud

# 可选：全局安装 AGY 插件与 ZCode 四事件防漂移钩子
python scripts/bootstrap_dev.py --install-hooks
```

### 测试与校验

```powershell
# 后端、双核 UKB、四槽编译与 MCP 子进程回归（25 项）
python -m pytest tests -q --tb=short

# 前端类型检查与生产构建
pnpm.cmd --dir frontend exec tsc --noEmit
pnpm.cmd --dir frontend run build

# 基线 8 关严格检查
python skills/anchorline-architect/runtime/scripts/anchorline_cli.py --root . check --strict
```

### 切换大模型直连或开源 ZCode 后端

```powershell
# 通道 1（默认）：本地 10 角色专家引擎（零外部依赖）
$env:KAOYAN_AGENT_BACKEND = "demo"

# 通道 2：任意 OpenAI 兼容流式大模型（运行时注入密钥，勿写入代码仓）
$env:KAOYAN_AGENT_BACKEND = "llm"
$env:KAOYAN_LLM_BASE_URL = "https://api.deepseek.com/v1"
$env:KAOYAN_LLM_MODEL = "deepseek-chat"
$env:KAOYAN_LLM_API_KEY = "<YOUR_API_KEY>"

# 通道 3：开源 ZCode CLI 子进程隔离
$env:KAOYAN_AGENT_BACKEND = "zcode"
$env:ZCODE_CJS_PATH = "<ZCODE_CLI_PATH>"
```

详细接入协议见 [docs/ZCODE_MULTI_AGENT_HANDOFF.md](./docs/ZCODE_MULTI_AGENT_HANDOFF.md)。

---

## 文档导航

- **架构与接口速查**：[docs/ARCHITECTURE_AND_API_REFERENCE.md](./docs/ARCHITECTURE_AND_API_REFERENCE.md)
- **功能全景设计**：[功能全景设计方案.md](./功能全景设计方案.md)
- **知识库与自进化**：[知识库与自进化设计方案.md](./知识库与自进化设计方案.md)
- **UKB 复用与适配**：[UKB复用与改造适配方案.md](./UKB复用与改造适配方案.md)
- **领域数据包与 Schema**：[docs/考研领域数据包与数据库Schema详细设计.md](./docs/考研领域数据包与数据库Schema详细设计.md)
- **前端视觉与 ZCode 接入**：[docs/前端UI设计与ZCode多Agent接入框架方案.md](./docs/前端UI设计与ZCode多Agent接入框架方案.md)
- **多 Agent 开发者接入手册**：[docs/ZCODE_MULTI_AGENT_HANDOFF.md](./docs/ZCODE_MULTI_AGENT_HANDOFF.md)
- **AnchorLine 最高基线文档（v1.0）**：[.anchorline/docs/README.md](./.anchorline/docs/README.md)

---

## License

[MIT](./LICENSE)
