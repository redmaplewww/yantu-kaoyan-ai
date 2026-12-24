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
  { id: "zcode", label: "开源 ZCode 多 Agent 接入" },
  { id: "admin", label: "安全护栏与管理后台" },
];

export default function GlassBoxMemoryView() {
  const [tab, setTab] = useState("me");
  const { data: gb, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/ukb/glassbox"),
    [],
  );
  const { data: admin } = useResource<AdminOverview>(() => api.get("/api/admin/overview"), []);
  const [notice, setNotice] = useState("");

  const manageRule = async (entryId: string, action: "pin" | "disable" | "enable") => {
    try {
      await api.patch(`/api/ukb/rules/${encodeURIComponent(entryId)}`, { action });
      setNotice("规则状态已更新");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "操作失败");
    }
  };

  if (loading && !gb) return <Loading label="正在读取 AI 认知档案…" />;
  if (error && !gb) return <ErrorNotice message={error} onRetry={reload} />;

  const gaps: any[] = gb?.open_gaps ?? [];
  const rules: any[] = gb?.personal_rules ?? gb?.rules ?? [];
  const slots = admin?.agent_role_slots ?? admin?.role_slots ?? [];
  const guardrails = admin?.safety_guardrails ?? admin?.guardrails ?? [];
  const runs = admin?.recent_agent_runs ?? admin?.agent_runs ?? [];

  return (
    <div className="view">
      <div className="view-head">
        <h2>AI 认知与接入</h2>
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
                {rules.map((r) => (
                  <div key={r.entry_id} className="card-inner stack-sm">
                    <div className="row-between">
                      <strong>{r.title}</strong>
                      <Pill tone={r.status === "active" ? "success" : "warning"}>{r.status}</Pill>
                    </div>
                    <div className="actions-row">
                      <button type="button" className="btn btn-sm" onClick={() => manageRule(r.entry_id, "pin")}>置顶</button>
                      <button type="button" className="btn btn-sm" onClick={() => manageRule(r.entry_id, "disable")}>停用</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="gb" id="zcode" active={tab === "zcode"}>
        <div className="stack">
          <FrameSection title="预留 10 大智能体角色插槽（可接入开源 ZCode）">
            {slots.length === 0 ? (
              <Empty>暂无角色插槽信息。</Empty>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>序号</th><th>角色标识</th><th>职责名称</th><th>运行通道</th><th>状态</th></tr></thead>
                  <tbody>
                    {slots.map((s) => (
                      <tr key={s.slot_id}>
                        <td className="num">{s.slot_index}</td>
                        <td className="small">{s.role_id}</td>
                        <td>{s.label}</td>
                        <td className="small muted">{s.runtime}</td>
                        <td><Pill tone={s.status === "active" ? "success" : "primary"}>{s.status}</Pill></td>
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
            <div className="small muted" style={{ marginBottom: 8 }}>
              待审单：{admin?.intake_pending_count ?? 0} 条 · 年度大纲切版入口已预留
            </div>
            {(admin?.recent_intake ?? []).length === 0 ? (
              <Empty>当前没有待人工审核的公共入库提案。</Empty>
            ) : (
              <div className="stack-sm">
                {(admin?.recent_intake ?? []).slice(0, 5).map((item: any) => (
                  <div key={item.intake_id} className="card-inner row-between small">
                    <span>{item.submitter} · {item.mode}</span>
                    <Pill>{item.state}</Pill>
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
