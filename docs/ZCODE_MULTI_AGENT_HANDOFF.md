# 开源 ZCode 多 Agent 接入交接手册

本文档面向负责实现考研 AI **多 Agent 编排与真实模型策略**的开发者。底层双核知识库（`Public UKB` + `Personal UKB`）、26 表业务库、无 RAG 四槽位上下文编译器、SSE 流式接口、MCP 服务与前端 UI 均已就绪，你只需接入开源 ZCode 工作流并按契约回吐事件。

---

## 1. 需要你实现的部分 vs 已就绪的底座

- **已就绪（请复用，勿另建平行数据库）**：
  - `backend/ukb_core/`：双实例 UKB 事务引擎、去外壳概念簇、跨措辞缺口合并、`5A+5B` 进化、双盲隔离 `CategoryGuard`；
  - `backend/kb/context_compiler.py`：无 RAG 四槽位上下文编译器 `compile_context(...)`；
  - `backend/agent_bridge/contracts.py` & `gateway.py`：统一数据模型与 `AgentGateway` 接口；
  - `backend/agent_bridge/zcode_adapter.py`：按开源 ZCode `13-automation.md` 规范编写的隔离启动与 `stream-json` 解析骨架；
  - `backend/mcp_server/kaoyan_mcp.py`：零依赖 stdio MCP 服务（4 工具）；
  - `zcode-plugin/`：本地插件骨架（`.zcode-plugin/plugin.json` + `skills/kaoyan-tutor-protocol/SKILL.md`）。
- **交给你扩展**：
  - 在 ZCode 插件与 `dynamic-workflows` 中编排 10 类专业角色（规划师、择校参谋、数学导师、费曼较真学生、出题官、英语阅读/写作教练、政治排雷官、专业课助教、阅卷官、复试面试官）；
  - 将真实视觉 OCR（拍照手写分离）、语音 ASR/TTS、外部权威考情核验接进对应工具；
  - 完善 `ZCodeOpenSourceAdapter` 中的自定义事件映射与失败重试策略。

## 2. 自动挂载 Skills、插件与 MCP 服务（已开箱配齐）

仓库根目录已提交 `.zcode/config.json`、`.agents/skills.json`、`.mcp.json` 与 `AGENTS.md`，克隆后在开源 ZCode 中直接打开项目即可自动加载：

- **`skills/`**（8 个内置必备技能，含 `anchorline-architect` 三视角基线工作台便携运行时、`anchorline-governor`、`kaoyan-tutor-protocol` 等，见 [skills/README.md](../skills/README.md)）；
- **`zcode-plugin/`**（本地插件骨架）；
- **`kaoyan_kb` MCP**（`backend/mcp_server/kaoyan_mcp.py`）与 **`anchorline` MCP**（`skills/anchorline-architect/runtime/scripts/run_mcp.py`）。

如需一键检查环境或拉起三视角基线工作台：

```powershell
python scripts/bootstrap_dev.py --check
python scripts/bootstrap_dev.py --workbench
```

若需手动在用户级配置中单独挂载 `kaoyan_kb` MCP，参考如下配置（绝对路径按实际部署调整）：

```json
{
  "features": { "mcp": true },
  "mcp": {
    "servers": {
      "kaoyan_kb": {
        "type": "stdio",
        "command": "py",
        "args": ["-3.10", "-I", "backend/mcp_server/kaoyan_mcp.py"],
        "env": {
          "KAOYAN_DATA_ROOT": "./data",
          "KAOYAN_USER_ID": "u_demo"
        },
        "enabled": true,
        "timeoutMs": 30000
      }
    }
  }
}
```

可用工具清单：
1. `kaoyan_consult_kb(query, domain, mode, blind_preset)`：立体检索公共库 + 个人库知识卡、未解盲区 `open_gaps` 与 L3 跨域原理桥；
2. `kaoyan_read_kb(scope, entry_id, blind_preset)`：按规范 ID 读取完整知识卡，盲测越界返回 `OUT_OF_BLIND_SCOPE`；
3. `kaoyan_get_student_twin(user_id, subject)`：获取考纲锁、薄弱考点、顽固病灶与近期五维打分；
4. `kaoyan_stage_evolution(user_id, payload)`：将错因病灶/教学偏好作为 `trial` 或 `candidate` 提案写入个人库（**底层硬禁止直写 `active`**）。

## 3. 安全与合规红线（不可绕过）

1. **进程隔离**：每次独立用户/任务使用独立 `ZCODE_DATA_BASE_DIR`，严禁并发争用 `--continue`；
2. **参数安全**：`subprocess` 一律传参数数组且 `shell=False`，严禁把用户输入或模型输出拼接成 shell 命令；
3. **双盲防泄题**：模考与阶段门禁考核调用 MCP 时必传 `blind_preset="mock_exam_strict"`；
4. **反幻觉溯源**：涉及分数线、统招名额、政策条文时，若 `slot1_hard_constraints` 无 `source_ref`，必须显式告知“暂无最新官方数据，请以目标校研招网为准”；
5. **只读红线**：严禁写回 `UKB v3.1 上游参考实现` 与 `<ZCODE_UPSTREAM_REPO>`。

## 4. 最小联调步骤

```powershell
# 1. 验证本地插件清单
zcode plugins validate ./zcode-plugin --json

# 2. 切换后端至 ZCode 模式
$env:KAOYAN_AGENT_BACKEND = "zcode"
$env:ZCODE_CJS_PATH = "<ZCODE_CLI_PATH>"

# 3. 运行全链路回归
py -3.10 -m pytest tests -q --tb=short
```
