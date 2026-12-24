# 前端 UI 设计与开源 ZCode 多 Agent 接入框架方案

> 本方案定义「研途」的**书院纸感书桌**视觉与交互系统（5 分组 · 11 工作台 · 49 二级页签），以及面向外部多 Agent 协作者的**开源 ZCode 接入框架与标准契约**。

---

## 一、 前端 UI 视觉与交互设计规范

### 1.1 视觉语言：「书院纸感书桌」

放弃泛滥的深紫渐变、发光霓虹与单调灰框后台感，塑造克制、护眼、有纸墨专注感的学术书桌：

- **日间模式（默认 · 宣纸暖底）**：
  - 画布 `--bg-canvas: #F4F1E8`、独立侧栏 `--bg-sidebar: #EBE5D8`、卡片象牙白 `--bg-card: #FCFBF7`、输入/浮层 `--bg-elevated: #FFFFFF`、细槽 `--bg-subtle: #EFEAE0`。
  - 松烟墨正文 `--text-primary: #171B20`、次要 `--text-secondary: #4A525D`、弱化 `--text-tertiary: #666D79`。
  - 纸纹边线 `--border: #DFD8C8`、控件强边 `--border-strong: #9F9684`（满足非文本对比度 ≥ 3:1）。
  - **黛青主色** `--primary: #1D4E6B`、**朱砂印泥点睛** `--vermilion: #B54434`（方章、今日焦点印记、断点诊断警示）、**缃黄书签** `--ochre: #9A6514`。
- **夜间模式（玄墨夜读）**：低眩光墨纸 `#111418`、侧栏 `#0D1014`、卡片 `#171C22`、浅黛青 `#7AB0D4`、柔朱砂 `#E07A6B`。
- **字体秩序**：`h1 / h2 / 书签大数字 / 单词词头 / 数学公式块` 启用衬线体（Songti / Noto Serif SC / Georgia），正文与表单维持清晰无衬线，所有数值强制 `tabular-nums`。
- **现代 Web 规范**：声明 `color-scheme` 与 `accent-color`；动态混色统一使用 `color-mix(in oklab, ...)`；提供 `@media (forced-colors: active)` 系统高对比回退。

### 1.2 应用外壳与反 AI 味文案铁律（`clean-ui-copy`）

- **外壳骨架**：左书斋侧栏（`244px`，朱砂双线方章 `研` + 目标备考书签卡 + 5 分组 11 工作台导航 + 夜间/专注工具栏）+ 右主书案（精简 sticky 面包屑顶栏，消除重复导航按钮堆砌）+ 右侧 AI 导师抽屉（`≥ 1340px` 并排停靠，窄屏浮层滑出）。
- **文案铁律**：产品名纯中文「研途」；零版本号后缀与装饰徽章堆叠；零全大写英文眉标；零复读机式副标题（`.view-sub` 已清零）；面向考生界面零底层工程术语（存储引擎、向量/切片等）；指标区仅展示随学习行为实时变化的真实业务数据。

### 1.3 原生零依赖可视化与交互组件

| 组件 | 应用场景 | 实现方式 |
| :--- | :--- | :--- |
| `SegmentedControl` | 数学 5 卷种、英语 2 卷种、讲解 3 档切换 | 避免双层 Tab 上下叠罗汉，提供 `aria-pressed` |
| `StrikeDots` | 数学错题 3 振出狱、知识库 3 轮验证晋升 | `● ● ○` 圆点 + 计数，直观追踪掌握度 |
| **SVG 番茄专注表盘** | 今日书桌 · 番茄专注与心流 | `220×220` `circle` `stroke-dashoffset` 动态进度环 |
| **SVG 五维能力雷达图** | 今日书桌 · 五维打分 | 正五边形网格 + 黛青半透明多边形 + 朱砂顶点 |
| **SVG 预估总分折线图** | 今日书桌 · 成长曲线 | 近 7 次快照折线、面积渐变与数值标注 |
| **稿纸感 `FormulaBlock`** | 数学工坊 & 导师抽屉 | 细方格稿纸底纹 + 黛青左竖线 + 衬线整块公式 |
| **考纲掌握度热力矩阵** | 数学工坊 · 查漏补缺雷达 | 掌握/巩固/待抢修/未开始四态色块卡片网格 |
| **立体宣纸单词翻卡台** | 英语工坊 · 背单词引擎 | 居中 `680px` 卡片、大字衬线词头、翻面真题原句 |
| **长难句语法切分示范** | 英语工坊 · 待读精读 | 主干实线、从句虚线、转折底纹与意群聚光推进 |
| **纵向 `.timeline` 时间轴** | 晚间复盘、考务日历、史纲关键节点 | 竖线串联圆点节点，突出当前/近期重点 |
| **三柱色带 & 双栏浏览** | 知识库中心 | `道/术/戒` 松绿/黛青/朱砂色带 + 公共/个人侧边标识 |

### 1.4 完整信息架构（5 分组 · 11 工作台 · 49 二级页签）

1. **今日书桌（4）**：今日排程与打卡 / 番茄专注与心流 / 五维打分与成长曲线 / 晚间复盘与心晴急救
2. **个人资料（4）**：三维考生画像 / 志愿目标与主线书单 / 场景模式与建议阈值 / 纸电导出、备份与反馈
3. **择校与规划（5）**：专业选择与方向诊断 / 智能择校漏斗与 PK 台 / 动态择校校准器 / 四阶段规划与微习惯 / 阶段考核与考务雷达
4. **数学工坊（6）**：分层知识点讲解 / 错题收集与断点诊所 / 针对性三阶变式 / 费曼讲题与追问台 / 考纲查漏补缺雷达 / 计算力特训与资料导出
5. **英语工坊（6）**：语境背单词引擎 / 待读池与精读工作台 / 四步翻译教练 / 写作习惯与真题精批 / 语感培养工坊 / 英语模拟题与 7 类资料
6. **政治工坊（5）**：五科图谱与专题对比 / 政治习惯微任务 / 选择题刷题与多选排雷 / 年度时政热点映射 / 分析题抽背与模拟卷
7. **专业课工坊（5）**：科目模式与参考书编译 / 章节知识树与复习记录 / 目标校真题深挖 / 文理双轨错题与论述代码 / 跨考生零基础护航
8. **全真模考舱（3）**：单科与两天四科连考 / 考场策略与耗时止损 / 考前 14 天冲刺驾驶舱
9. **复试与调剂（4）**：考后三档估分与研判 / 复试简历与导师 50 问 / 复试英语口语与听力 / 导师套磁与调剂参谋
10. **知识库中心（4）**：四级知识库浏览 / 知识入库与文档编译 / 动态生长图谱 / 自进化验证与盲测沙盒
11. **AI 认知与接入（3）**：AI 脑中的我 / 开源 ZCode 多 Agent 接入 / 安全护栏与管理后台

---

## 二、 面向开源 ZCode 的多 Agent 接入框架

```text
前端 TutorDrawer / 业务视图
        │  POST /api/agent/stream (SSE)
        ▼
FastAPI (backend/main.py)
        │  1. 调用无 RAG 上下文编译器 (context_compiler.py)
        │     装配四槽位 JSON：硬约束溯源 / 目标知识 / 个人孪生 / 可下钻目录
        ▼
AgentGateway (backend/agent_bridge/gateway.py)
   ├── [默认] DemoRuleAdapter  (零依赖演示，验证全链路与公式块 SSE)
   └── [可切换] ZCodeOpenSourceAdapter
           │  参数数组 + 受控环境白名单 + 独立 ZCODE_DATA_BASE_DIR + --resume
           ▼
    开源 ZCode CLI / 子代理 / dynamic-workflows
           │  通过 stdio MCP 协议按需下钻读写知识库
           ▼
    backend/mcp_server/kaoyan_mcp.py (遵守 CategoryGuard 双盲防剧透门禁)
           │
           ├── kaoyan_consult_kb       (立体查询 Public + Personal UKB)
           ├── kaoyan_read_kb          (按规范 ID 精读知识卡，拦截越界/盲测)
           ├── kaoyan_get_student_twin (读取掌握度、病灶与偏好规则)
           └── kaoyan_stage_evolution  (提交 Candidate 进化提案，禁直写 active)
```

### 2.1 环境变量切换（零代码改动接入）

| 环境变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `KAOYAN_AGENT_BACKEND` | `demo` | 设为 `zcode` 即可切换至 `ZCodeOpenSourceAdapter` |
| `ZCODE_CLI_CMD` | 空 | 开源 ZCode 可执行文件或 Node 启动入口路径 |
| `ZCODE_CJS_PATH` | 空 | 使用 Node bundle 时指定 `zcode.cjs` 路径 |
| `ZCODE_DATA_ROOT` | `data/zcode_runs` | 每个学生/任务隔离的 `ZCODE_DATA_BASE_DIR` 根目录 |
| `ZCODE_TIMEOUT_SEC` | `180` | 单回合执行超时保护 |

### 2.2 标准 SSE 事件契约（`AgentStreamEvent`）

`POST /api/agent/stream` 输出标准 SSE 行 `data: {"type": "<event>", "data": {...}}\n\n`：

1. `meta`：`{run_id, adapter, role, blind_preset, context_hash, slots_summary}`
2. `text_delta`：`{text}`（清洗过思维链的增量文本）
3. `latex_block`：`{latex}`（完整公式块一次性插入）
4. `artifact`：`{kind, title, payload}`（结构化变式题、排雷表、评分雷达等）
5. `action_chips`：`{chips: [{id, label, action}]}`（快捷跟进动作）
6. `writeback_proposal`：`{status, items}`（提交给 Personal UKB 的 `trial/candidate` 候选沉淀）
7. `done` / `error`：结束标识与结构化错误码
