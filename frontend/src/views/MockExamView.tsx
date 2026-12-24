import { useEffect, useState } from "react";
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
  const [liveSubject, setLiveSubject] = useState("math");
  const [liveSession, setLiveSession] = useState<any>(null);
  const [liveAnswers, setLiveAnswers] = useState<Record<string, string>>({});
  const [liveElapsed, setLiveElapsed] = useState(0);
  const [liveResult, setLiveResult] = useState<any>(null);
  const [notice, setNotice] = useState("");

  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/mockexam/workspace"),
    [],
  );

  useEffect(() => {
    api.get<{ checked: Record<string, boolean> }>("/api/mockexam/sprint-state")
      .then((res) => setChecked(res.checked ?? {}))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!liveSession) return;
    const t = window.setInterval(() => setLiveElapsed((s) => s + 1), 1000);
    return () => window.clearInterval(t);
  }, [liveSession]);

  const startLiveMock = async () => {
    try {
      const res = await api.post<any>("/api/mockexam/start", { subject: liveSubject });
      setLiveSession(res);
      setLiveAnswers({});
      setLiveElapsed(0);
      setLiveResult(null);
      setNotice("已进入严格双盲模考状态，已屏蔽考纲/解析/模板/病灶");
    } catch (e: any) {
      setNotice(e?.message || "启动失败");
    }
  };

  const submitLiveMock = async () => {
    if (!liveSession) return;
    const mins = Math.max(1, Math.round(liveElapsed / 60));
    const timings: Record<string, number> = {};
    for (const q of liveSession.questions ?? []) {
      timings[q.id] = Math.max(1, Math.round(mins / Math.max(1, liveSession.questions.length)));
    }
    try {
      const res = await api.post<any>("/api/mockexam/submit", {
        subject: liveSubject,
        answers: liveAnswers,
        timings,
        stoploss_alerts: liveElapsed > 300 ? 1 : 0,
      });
      setLiveResult(res);
      setLiveSession(null);
      setNotice(`交卷完成：得分 ${res.total_score}，${res.wrong_count} 道失分题已自动下沉错题本`);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "交卷失败");
    }
  };

  const toggleSprintCheck = (key: string) => {
    setChecked((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      api.post("/api/mockexam/sprint-state", { checked: next }).catch(() => {});
      return next;
    });
  };

  if (loading && !data) return <Loading label="正在加载全真模考舱…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无模考数据。</Empty>;

  const mocks: any[] = data.mocks ?? data.sessions ?? [];
  const latest = data.latest_mock;
  const stoploss = data.stoploss ?? {};
  const mathStop = stoploss.math_stoploss_minutes ?? data.stoploss_minutes ?? {};
  const sprintDays: any[] = data.sprint_14_days ?? data.sprint_checklist ?? [];
  const blindStatus = data.blind_status ?? {};

  const heatEntries: { label: string; value: number }[] = (() => {
    const raw = latest?.pacing_heatmap;
    if (!raw) return [];
    if (Array.isArray(raw)) {
      return raw.map((item, idx) =>
        typeof item === "object" && item !== null
          ? { label: String(item.question ?? `第 ${idx + 1} 题`), value: Number(item.minutes ?? item.spent ?? 0) }
          : { label: `区块 ${idx + 1}`, value: Number(item) },
      );
    }
    return Object.entries(raw).map(([k, v]) => ({
      label: k,
      value: Number(typeof v === "object" && v !== null ? (v as any).minutes ?? 0 : v),
    }));
  })();

  const mm = String(Math.floor(liveElapsed / 60)).padStart(2, "0");
  const ss = String(liveElapsed % 60).padStart(2, "0");

  return (
    <div className="view">
      <div className="view-head">
        <h2>全真模考舱</h2>
        <div className="actions-row">
          <select className="select" style={{ width: 110 }} value={liveSubject} onChange={(e) => setLiveSubject(e.target.value)}>
            <option value="math">数学</option>
            <option value="english">英语</option>
            <option value="politics">政治</option>
            <option value="major">专业课</option>
          </select>
          <button type="button" className="btn btn-vermilion btn-sm" onClick={startLiveMock}>
            开考严格盲测
          </button>
          <TutorActionButton
            role="examiner"
            domain="math2"
            blind_preset="mock_exam_strict"
            prompt="请进入严格模考模式，出一套 30 分钟数学二限时小测题，暂不给出答案与提示。"
            label="导师出题"
          />
        </div>
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
        </div>
      ) : null}

      <div className="metrics-row">
        <Metric label="已完成模考" value={blindStatus.total_mock_count ?? mocks.length} />
        <Metric label="严格盲测场次" value={blindStatus.strict_session_count ?? 0} accent />
        <Metric label="选填建议止损" value={`${mathStop.choice_fill ?? 5} 分钟`} />
        <Metric label="解答建议止损" value={`${mathStop.calculation ?? 15} 分钟`} />
        <Metric label="累计超时提醒" value={stoploss.total_alerts ?? 0} />
      </div>

      {liveSession ? (
        <FrameSection
          title={`正在进行：${liveSubject} 严格双盲限时模考`}
          actions={<Pill tone={liveElapsed > 300 ? "danger" : "primary"}>已用时 {mm}:{ss}</Pill>}
        >
          <div className="stack-sm">
            {(liveSession.questions ?? []).map((q: any) => (
              <div key={q.id} className="card-inner stack-sm">
                <strong className="small">{q.title} · {q.stem}</strong>
                {q.options?.length > 0 ? (
                  <div className="chips">
                    {q.options.map((opt: string) => (
                      <button
                        key={opt}
                        type="button"
                        className={`btn btn-sm${liveAnswers[q.id] === opt ? " btn-primary" : ""}`}
                        onClick={() => setLiveAnswers((p) => ({ ...p, [q.id]: opt }))}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                ) : (
                  <textarea
                    className="textarea"
                    rows={3}
                    placeholder="填写核心步骤或要点"
                    value={liveAnswers[q.id] ?? ""}
                    onChange={(e) => setLiveAnswers((p) => ({ ...p, [q.id]: e.target.value }))}
                  />
                )}
              </div>
            ))}
            <button type="button" className="btn btn-primary" onClick={submitLiveMock}>交卷并自动下沉错题</button>
          </div>
        </FrameSection>
      ) : null}

      {liveResult ? (
        <div className="card-inner is-subtle small" style={{ marginBottom: 12 }}>
          <strong>本场得分：{liveResult.total_score}</strong> · 用时 {liveResult.duration_minutes} 分钟 · 自动下沉错题 {liveResult.wrong_count} 道
        </div>
      ) : null}

      <Tabs idPrefix="mock" tabs={MOCK_TABS} value={tab} onChange={setTab} label="全真模考模块" />

      <TabPanel idPrefix="mock" id="full" active={tab === "full"}>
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
            {mocks.length === 0 ? <Empty>暂无模考记录。</Empty> : (
              <div className="stack-sm">
                {mocks.map((m) => (
                  <div key={m.id} className="card-inner row-between">
                    <div>
                      <strong>{m.subject}</strong>
                      <div className="small muted">{m.duration_minutes} 分钟 · {m.blind_preset}</div>
                    </div>
                    <Pill tone="primary">{m.total_score} 分</Pill>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="mock" id="pacing" active={tab === "pacing"}>
        <FrameSection title="最近一次模考耗时热力诊断">
          {heatEntries.length === 0 ? <Empty>暂无耗时分布数据。</Empty> : (
            <div className="stack-sm">
              {heatEntries.slice(0, 12).map((item, idx) => (
                <Bar key={idx} label={item.label} value={item.value} max={Math.max(60, item.value)} />
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="mock" id="sprint" active={tab === "sprint"}>
        <FrameSection title="考前 14 天极简冲刺清单（禁开新偏题，自动保存勾选）">
          {sprintDays.length === 0 ? <Empty>暂无冲刺计划数据。</Empty> : (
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
                        <input type="checkbox" checked={Boolean(checked[key])} onChange={() => toggleSprintCheck(key)} />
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
