# 增量测试文档：个人资料、知识库中心与 11 大工作台框架

## 0. 元信息
- **对应开发文档**：`./dev-spec.md`
- **隔离红线**：所有测试使用 `tmp_path` 覆写 `KAOYAN_DATA_ROOT`，严禁污染 `<PROJECT_ROOT>\data\`、`UKB v3.1 上游参考实现` 与 `<ZCODE_UPSTREAM_REPO>`。

## 1. 用例追溯矩阵（REQ ↔ TC）

| 用例 | 映射需求 | 验证内容与断言 |
| :--- | :--- | :--- |
| `TC-11` | `REQ-11` | `GET/PUT /api/profile` 持久化昵称/卷种/书单/场景模式且二次读取一致；`PUT /api/profile/thresholds` 写用户覆盖文件不改仓库默认 JSON；`GET /api/profile/export` 返回完整备份含 `Content-Disposition`；`POST /api/feedback` 成功落盘 `feedback.jsonl` |
| `TC-12` | `REQ-12` | `GET /api/kb/overview` 返回公共+个人库统计；`GET /api/kb/entries` 支持 `scope/category/query` 过滤；`POST /api/kb/entries` 创建 `trial` 个人卡；**负向**：传 `status='active'` 返回 `400`；`mock_exam_strict` 读取被禁 `exams` 条目返回 `403` 与 `OUT_OF_BLIND_SCOPE` |
| `TC-13` | `REQ-12` | `POST /api/kb/compile-doc` 创建导入记录并在 Personal UKB 生成知识卡；`GET /api/kb/living-graph` 返回三柱/缺口/跨域桥；`POST /api/kb/trials/{id}/validate` 连过 3 轮自动晋升 `active`；`POST /api/kb/context-preview` 在 `mock_exam_strict` 下屏蔽 `syllabus/exams/templates/memory` |
| `TC-14` | `REQ-13` | `POST /api/tasks` 新增任务可被 `GET /api/dashboard` 查到；`POST /api/english/reading/import` 导入待读可被英语工坊查到；`POST /api/subjective/submit` 存档返回 ID；5 个新增聚合路由（`politics`/`major`/`mockexam`/`reexam`/`admin`）与既有旧路由全部返回 `200` |
| `TC-15` | 回归 | 既有 `tests/` 下全部 21 项用例 100% 通过（0 failed, 0 skipped） |
| `TC-16` | `REQ-14..18` | `pnpm.cmd --dir frontend exec tsc --noEmit` 与 `pnpm.cmd --dir frontend run build` 退出码 `0`；静态检查 `frontend/src/` 无禁用 AI 味词 |

## 2. 必跑验证命令
```powershell
py -3.10 -m pytest tests -q --tb=short
pnpm.cmd --dir frontend exec tsc --noEmit
pnpm.cmd --dir frontend run build
```
