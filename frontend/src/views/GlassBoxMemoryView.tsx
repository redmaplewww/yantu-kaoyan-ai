import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import type { AdminOverview } from "../types";
import {
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Pill,
  TabPanel,
  Tabs,
} from "../components/ui";

const GB_TABS = [
  { id: "me", label: "AI 脑中的我" },
  { id: "zcode", label: "多智能体引擎与 10 角色" },
  { id: "admin", label: "安全护栏与管理后台" },
];

export default function GlassBoxMemoryView() {
  const [tab, setTab] = useState("me");
  const { data: gb, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/ukb/glassbox"),
    [],
  );
  const { data: admin, reload: reloadAdmin } = useResource<AdminOverview>(() => api.get("/api/admin/overview"), []);
  const { data: agentStatus, reload: reloadStatus } = useResource<Record<string, any>>(() => api.get("/api/agent/status"), []);
  const [notice, setNotice] = useState("");
  const [llmUrl, setLlmUrl] = useState("https://api.openai.com/v1");
  const [llmModel, setLlmModel] = useState("deepseek-chat");
  const [llmKey, setLlmKey] = useState("");

  const manageRule = async (entryId: string, action: "pin" | "unpin" | "disable" | "enable") => {
    try {
      await api.patch(`/api/ukb/rules/${encodeURIComponent(entryId)}`, { action });
      setNotice("规则状态已更新");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "操作失败");
    }
  };

  const switchBackend = async (backend: string) => {
    try {
      await api.post("/api/agent/config", { backend });
      setNotice(`已切换对话引擎为：${backend}`);
      reloadStatus();
      reloadAdmin();
    } catch (e: any) {
      setNotice(e?.message || "切换失败");
    }
  };

  const saveLlmRuntime = async () => {
    try {
      await api.post("/api/agent/config", {
        backend: "llm",
        base_url: llmUrl.trim(),
        model: llmModel.trim(),
        api_key: llmKey.trim() || undefined,
      });
      setLlmKey("");
      setNotice("已写入本次运行时模型配置（仅驻留内存，不写入代码仓库）");
      reloadStatus();
      reloadAdmin();
    } catch (e: any) {
      setNotice(e?.message || "保存失败");
    }
  };

  const decideIntake = async (intakeId: string, decision: "approve" | "reject") => {
    try {
      await api.post(`/api/admin/intake/${encodeURIComponent(intakeId)}/decide`, { decision });
      setNotice(decision === "approve" ? "已批准该公共提案" : "已驳回该公共提案");
      reloadAdmin();
    } catch (e: any) {
      setNotice(e?.message || "审批失败");
    }
  };

  if (loading && !gb) return <Loading label="正在读取 AI 认知档案…" />;
  if (error && !gb) return <ErrorNotice message={error} onRetry={reload} />;

  const gaps: any[] = gb?.open_gaps ?? gb?.personal?.open_gaps ?? [];
  const rules: any[] = gb?.personal_rules ?? gb?.personal?.rules ?? gb?.rules ?? [];
  const roleDetails: any[] = admin?.multi_agent_roles ?? agentStatus?.multi_agent_roles ?? [];
  const slots = admin?.agent_role_slots ?? admin?.role_slots ?? [];
  const guardrails = admin?.safety_guardrails ?? admin?.guardrails ?? [];
  const runs = admin?.recent_agent_runs ?? admin?.agent_runs ?? [];
  const queue = admin?.public_intake_queue ?? [];
  const currentBackend = agentStatus?.current_backend ?? admin?.engine_runtime?.current_backend ?? "demo";

  return (
    <div className="view">
      <div className="view-head">
        <h2>AI 认知与接入</h2>
        <Pill tone="primary">{agentStatus?.engine_label ?? "本地专家引擎"}</Pill>
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
        </div>
      ) : null}

      <Tabs idPrefix="gb" tabs={GB_TABS} value={tab} onChange={setTab} label="认知与接入模块" />

      <TabPanel idPrefix="gb" id="me" active={tab === "me"}>
        <div className="grid-2">
          <FrameSection title="当前活跃盲区">
            {gaps.length === 0 ? (
              <Empty>暂无活跃盲区。</Empty>
            ) : (
              <div className="stack-sm">
                {gaps.map((g) => (
                  <div key={g.gap_id} className="card-inner row-between">
                    <div>
                      <strong>{g.title}</strong>
                      <div className="small muted">{g.domain} · 复现 {g.hit_count} 次</div>
                    </div>
                    <Pill tone="warning">待攻克</Pill>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>

          <FrameSection title="个人教学偏好规则">
            {rules.length === 0 ? (
              <Empty>暂无个人规则。</Empty>
            ) : (
              <div className="stack-sm">
                {rules.map((r) => {
                  const isDisabled = Boolean(r.disabled) || r.status === "deprecated";
                  const isPinned = Boolean(r.pinned);
                  return (
                    <div key={r.entry_id} className="card-inner stack-sm">
                      <div className="row-between">
                        <div className="row">
                          <strong>{r.title}</strong>
                          {isPinned ? <Pill tone="primary">已置顶</Pill> : null}
                        </div>
                        <Pill tone={r.status === "active" ? "success" : "warning"}>{r.status}</Pill>
                      </div>
                      <div className="actions-row">
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => manageRule(r.entry_id, isPinned ? "unpin" : "pin")}
                        >
                          {isPinned ? "取消置顶" : "置顶"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => manageRule(r.entry_id, isDisabled ? "enable" : "disable")}
                        >
                          {isDisabled ? "启用" : "停用"}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="gb" id="zcode" active={tab === "zcode"}>
        <div className="stack">
          <FrameSection title="对话引擎切换（三通道）">
            <div className="stack-sm">
              <div className="actions-row wrap">
                {[
                  ["demo", "本地 10 角色专家"],
                  ["llm", "大模型直连"],
                  ["zcode", "开源 ZCode"],
                ].map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    className={`btn btn-sm${currentBackend === id ? " btn-primary" : ""}`}
                    onClick={() => switchBackend(id)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="form-grid-3">
                <label className="field"><span>接口地址</span><input className="input" value={llmUrl} onChange={(e) => setLlmUrl(e.target.value)} /></label>
                <label className="field"><span>模型名</span><input className="input" value={llmModel} onChange={(e) => setLlmModel(e.target.value)} /></label>
                <label className="field"><span>密钥（仅内存）</span><input className="input" type="password" placeholder="留空读取环境变量" value={llmKey} onChange={(e) => setLlmKey(e.target.value)} /></label>
              </div>
              <div>
                <button type="button" className="btn btn-sm" onClick={saveLlmRuntime}>应用大模型运行时配置</button>
              </div>
            </div>
          </FrameSection>

          <FrameSection title="10 大专业角色编排表">
            {roleDetails.length === 0 && slots.length === 0 ? (
              <Empty>暂无角色信息。</Empty>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>角色</th><th>核心职责</th><th>协同伙伴</th><th>状态</th></tr></thead>
                  <tbody>
                    {(roleDetails.length ? roleDetails : slots).map((r: any) => (
                      <tr key={r.role_id}>
                        <td><strong>{r.label}</strong></td>
                        <td className="small">{r.mission || "多角色协同"}</td>
                        <td className="small muted">{(r.collaborators ?? []).join("、") || "—"}</td>
                        <td><Pill tone="success">已就绪</Pill></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </FrameSection>

          <FrameSection title="近期运行记录">
            {runs.length === 0 ? (
              <Empty>暂无调用记录。</Empty>
            ) : (
              <div className="stack-sm">
                {runs.slice(0, 6).map((r: any) => (
                  <div key={r.run_id} className="card-inner row-between small">
                    <span>{r.agent_role} · {r.adapter_backend} · {r.blind_preset}</span>
                    <Pill>{r.status}</Pill>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="gb" id="admin" active={tab === "admin"}>
        <div className="grid-2">
          <FrameSection title="内容安全与防幻觉护栏">
            <div className="stack-sm">
              {guardrails.map((g) => (
                <div key={g.rule_id} className="card-inner row-between">
                  <div>
                    <strong>{g.label}</strong>
                    <div className="small muted">作用范围：{g.scope}</div>
                  </div>
                  <Pill tone="success">{g.status}</Pill>
                </div>
              ))}
            </div>
          </FrameSection>

          <FrameSection title="公共知识待审队列">
            {queue.length === 0 ? (
              <Empty>当前没有待审核的公共入库提案。</Empty>
            ) : (
              <div className="stack-sm">
                {queue.map((item: any) => (
                  <div key={item.intake_id} className="card-inner row-between small">
                    <span>{item.submitter} · {item.mode}</span>
                    <div className="actions-row">
                      <button type="button" className="btn btn-success btn-sm" onClick={() => decideIntake(item.intake_id, "approve")}>批准</button>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => decideIntake(item.intake_id, "reject")}>驳回</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
