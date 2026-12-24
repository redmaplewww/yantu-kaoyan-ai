import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import {
  Bar,
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Metric,
  Pill,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const MOCK_TABS = [
  { id: "full", label: "单科与两天四科连考" },
  { id: "pacing", label: "考场策略与耗时止损" },
  { id: "sprint", label: "考前 14 天冲刺驾驶舱" },
];

export default function MockExamView() {
  const [tab, setTab] = useState("full");
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/mockexam/workspace"),
    [],
  );

  if (loading && !data) return <Loading label="正在加载全真模考舱…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无模考数据。</Empty>;

  const mocks: any[] = data.mocks ?? data.sessions ?? [];
  const latest = data.latest_mock;
  const stoploss = data.stoploss ?? {};
  const mathStop = stoploss.math_stoploss_minutes ?? data.stoploss_minutes ?? {};
  const sprintDays: any[] = data.sprint_14_days ?? data.sprint_checklist ?? [];
  const blindStatus = data.blind_status ?? {};

  return (
    <div className="view">
      <div className="view-head">
        <h2>全真模考舱</h2>
        <TutorActionButton
          role="math_tutor"
          domain="math2"
          blind_preset="mock_exam_strict"
          prompt="请进入严格模考模式，出一套 30 分钟数学二限时小测题，暂不给出答案与提示。"
          label="启动严格盲测"
          variant="primary"
        />
      </div>

      <div className="metrics-row">
        <Metric label="已完成模考" value={blindStatus.total_mock_count ?? mocks.length} />
        <Metric label="严格盲测场次" value={blindStatus.strict_session_count ?? 0} accent />
        <Metric label="选填建议止损" value={`${mathStop.choice_fill ?? 5} 分钟`} />
        <Metric label="解答建议止损" value={`${mathStop.calculation ?? 15} 分钟`} />
        <Metric label="累计超时提醒" value={stoploss.total_alerts ?? 0} />
      </div>

      <Tabs idPrefix="mock" tabs={MOCK_TABS} value={tab} onChange={setTab} label="全真模考模块" />

      <TabPanel idPrefix="mock" id="full" active={tab === "full"}>
        <div className="stack">
          <div className="grid-2">
            <FrameSection title="两天四科全真连考作息">
              <div className="stack-sm small">
                {[
                  ["第一天", "08:30–11:30", "思想政治理论", "primary"],
                  ["第一天", "14:00–17:00", "考研英语", "primary"],
                  ["第二天", "08:30–11:30", "考研数学 / 专业课一", "danger"],
                  ["第二天", "14:00–17:00", "专业课二", "warning"],
                ].map(([day, slot, sub, tone]) => (
                  <div key={`${day}-${slot}`} className="card-inner row-between">
                    <div className="row">
                      <Pill tone={tone as "primary" | "danger" | "warning"}>{day}</Pill>
                      <strong className="num">{slot}</strong>
                    </div>
                    <span>{sub}</span>
                  </div>
                ))}
              </div>
            </FrameSection>

            <FrameSection title="历史模考记录">
              {mocks.length === 0 ? (
                <Empty>暂无模考记录。</Empty>
              ) : (
                <div className="stack-sm">
                  {mocks.map((m) => (
                    <div key={m.id} className="card-inner row-between">
                      <div>
                        <strong>{m.subject}</strong>
                        <div className="small muted">
                          {m.duration_minutes} 分钟 · 预设 {m.blind_preset}
                        </div>
                      </div>
                      <Pill tone="primary">{m.total_score} 分</Pill>
                    </div>
                  ))}
                </div>
              )}
            </FrameSection>
          </div>
        </div>
      </TabPanel>

      <TabPanel idPrefix="mock" id="pacing" active={tab === "pacing"}>
        <FrameSection title="最近一次模考耗时热力诊断">
          {!latest || !latest.pacing_heatmap ? (
            <Empty>暂无耗时分布数据。</Empty>
          ) : (
            <div className="stack-sm">
              {Object.entries(latest.pacing_heatmap as Record<string, any>).map(([k, v]) => (
                <Bar
                  key={k}
                  label={k}
                  value={Number(typeof v === "object" ? v.minutes ?? v.spent ?? 0 : v)}
                  max={60}
                />
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="mock" id="sprint" active={tab === "sprint"}>
        <FrameSection title="考前 14 天极简冲刺清单（禁开新偏题）">
          {sprintDays.length === 0 ? (
            <Empty>暂无冲刺计划数据。</Empty>
          ) : (
            <div className="kv-grid">
              {sprintDays.slice(0, 14).map((d) => (
                <div key={d.day_index} className="card-inner stack-sm">
                  <div className="row-between">
                    <strong>倒计时 {d.days_left ?? 15 - d.day_index} 天</strong>
                    <span className="small muted">{d.date}</span>
                  </div>
                  <div className="small">{d.focus}</div>
                  {(d.checklist ?? []).map((item: string, idx: number) => {
                    const key = `${d.day_index}-${idx}`;
                    return (
                      <label key={key} className="row small" style={{ cursor: "pointer" }}>
                        <input
                          type="checkbox"
                          checked={Boolean(checked[key])}
                          onChange={() => setChecked((p) => ({ ...p, [key]: !p[key] }))}
                        />
                        <span>{item}</span>
                      </label>
                    );
                  })}
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>
    </div>
  );
}
