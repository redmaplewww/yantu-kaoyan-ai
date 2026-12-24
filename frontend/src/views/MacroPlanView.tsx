import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import {
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Pill,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const MACRO_TABS = [
  { id: "diag", label: "专业选择与方向诊断" },
  { id: "schools", label: "智能择校漏斗与 PK 台" },
  { id: "calib", label: "动态择校校准器" },
  { id: "plan", label: "四阶段规划与微习惯" },
  { id: "affairs", label: "阶段考核与考务雷达" },
];

export default function MacroPlanView() {
  const [tab, setTab] = useState("schools");
  const [zone, setZone] = useState("");
  const [mathType, setMathType] = useState("");
  const [pkCodes, setPkCodes] = useState<string[]>([]);
  const [notice, setNotice] = useState("");

  // 方向诊断状态
  const [goal, setGoal] = useState("employment");
  const [interest, setInterest] = useState("engineering");
  const [mathComfort, setMathComfort] = useState(3);
  const [isCross, setIsCross] = useState(false);
  const [diagResult, setDiagResult] = useState<any>(null);

  // 动态校准
  const [calibResult, setCalibResult] = useState<any>(null);

  // 新旧大纲对比
  const [oldSyl, setOldSyl] = useState("");
  const [newSyl, setNewSyl] = useState("");
  const [diffResult, setDiffResult] = useState<any>(null);

  // 阶段考核
  const [gatePaper, setGatePaper] = useState<any>(null);
  const [gateAnswers, setGateAnswers] = useState<Record<string, string>>({});
  const [gateResult, setGateResult] = useState<any>(null);

  const schoolsUrl = `/api/schools?zone=${encodeURIComponent(zone)}&math_type=${encodeURIComponent(mathType)}`;
  const { data: schoolData, loading: sLoading, error: sError, reload: reloadSchools } =
    useResource<Record<string, any>>(() => api.get(schoolsUrl), [schoolsUrl]);
  const { data: planData, reload: reloadPlan } = useResource<Record<string, any>>(() => api.get("/api/macro/plan"), []);
  const { data: mileData } = useResource<Record<string, any>>(() => api.get("/api/macro/milestones"), []);

  const schools: any[] = schoolData?.schools ?? schoolData?.items ?? [];
  const plans: any[] = planData?.plans ?? planData?.stages ?? [];
  const milestones: any[] = mileData?.milestones ?? [];

  const togglePk = (key: string) => {
    setPkCodes((prev) =>
      prev.includes(key) ? prev.filter((x) => x !== key) : prev.length < 4 ? [...prev, key] : prev,
    );
  };

  const lockTarget = async (school: any, tier: string) => {
    try {
      const fact = school.latest_fact ?? school.offerings?.[0]?.facts?.[0] ?? {};
      await api.post("/api/schools/target", {
        school_code: school.school_code,
        major_code: school.major_code ?? school.offerings?.[0]?.major_code ?? "085404",
        tier,
        target_score: Number(fact.score_line_total ?? 350) + 10,
      });
      setNotice(`已将 ${school.school_name} 设为「${tier === "reach" ? "冲刺" : tier === "safe" ? "保底" : "稳妥"}」志愿`);
      reloadSchools();
    } catch (e: any) {
      setNotice(e?.message || "锁定志愿失败");
    }
  };

  const loadMoreSchools = async () => {
    try {
      const res = await api.post<any>("/api/schools/import-preset", {});
      setNotice(`已载入扩展参考院校（新增 ${res.added ?? 0} 所，共 ${res.total_schools ?? 0} 所）`);
      reloadSchools();
    } catch (e: any) {
      setNotice(e?.message || "载入失败");
    }
  };

  const runDiagnose = async () => {
    try {
      const res = await api.post<any>("/api/macro/diagnose-major", {
        goal,
        interest,
        math_comfort: mathComfort,
        is_cross_exam: isCross,
      });
      setDiagResult(res.diagnosis);
    } catch (e: any) {
      setNotice(e?.message || "诊断失败");
    }
  };

  const applyDiagToProfile = async () => {
    if (!diagResult) return;
    try {
      await api.put("/api/profile", {
        math_type: diagResult.recommended_math_type,
        eng_type: diagResult.recommended_eng_type,
        is_cross_exam: isCross,
      });
      setNotice("已把推荐卷种同步到个人资料");
    } catch (e: any) {
      setNotice(e?.message || "同步失败");
    }
  };

  const runCalibrate = async (node: string) => {
    try {
      const res = await api.post<any>("/api/macro/calibrate", { node });
      setCalibResult(res);
    } catch (e: any) {
      setNotice(e?.message || "校准失败");
    }
  };

  const runReplan = async (mode: string, stageId?: string) => {
    try {
      const res = await api.post<any>("/api/macro/replan", { mode, stage_id: stageId });
      setNotice(res.message || "已完成重排");
      reloadPlan();
    } catch (e: any) {
      setNotice(e?.message || "重排失败");
    }
  };

  const runDiff = async () => {
    try {
      const res = await api.post<any>("/api/macro/syllabus-diff", {
        old_text: oldSyl || undefined,
        new_text: newSyl || undefined,
      });
      setDiffResult(res);
      if (!oldSyl) setOldSyl(res.old_text ?? "");
      if (!newSyl) setNewSyl(res.new_text ?? "");
    } catch (e: any) {
      setNotice(e?.message || "对比失败");
    }
  };

  const startGate = async () => {
    try {
      const paper = await api.get<any>("/api/macro/stage-gate/paper");
      setGatePaper(paper);
      setGateAnswers({});
      setGateResult(null);
    } catch (e: any) {
      setNotice(e?.message || "载入微考失败");
    }
  };

  const submitGate = async () => {
    try {
      const res = await api.post<any>("/api/macro/stage-gate/submit", { answers: gateAnswers });
      setGateResult(res);
      setNotice(res.message || "考核已提交");
      reloadPlan();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  const pkList = schools.filter((s) => pkCodes.includes(s.school_code));

  return (
    <div className="view">
      <div className="view-head">
        <h2>择校与规划</h2>
        <TutorActionButton
          role="school_advisor"
          domain="macro_policy"
          prompt="请结合我当前的目标分和剩余时间，给出冲/稳/保三档择校建议并标注核实来源。"
          label="请教择校参谋"
          variant="primary"
        />
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
        </div>
      ) : null}

      <Tabs idPrefix="macro-sub" tabs={MACRO_TABS} value={tab} onChange={setTab} label="择校与规划模块" />

      <TabPanel idPrefix="macro-sub" id="diag" active={tab === "diag"}>
        <div className="grid-2">
          <FrameSection title="专业方向与卷种测评">
            <div className="stack-sm">
              <label className="field">
                <span>读研核心目标</span>
                <select className="select" value={goal} onChange={(e) => setGoal(e.target.value)}>
                  <option value="employment">就业与实习优先（偏专硕）</option>
                  <option value="phd">读博与科研深造（偏学硕）</option>
                  <option value="both">兼顾评估</option>
                </select>
              </label>
              <label className="field">
                <span>学科赛道意向</span>
                <select className="select" value={interest} onChange={(e) => setInterest(e.target.value)}>
                  <option value="engineering">工学 / 计算机 / 电子</option>
                  <option value="econ">经济 / 金融</option>
                  <option value="mgmt">管理 / MBA / MPA</option>
                  <option value="humanities">文史哲 / 法学 / 教育</option>
                </select>
              </label>
              <label className="field">
                <span>数学基础舒适度（1 较弱 – 5 较强）</span>
                <input className="input num" type="range" min={1} max={5} value={mathComfort} onChange={(e) => setMathComfort(Number(e.target.value))} />
              </label>
              <label className="row small">
                <input type="checkbox" checked={isCross} onChange={(e) => setIsCross(e.target.checked)} />
                <span>计划跨专业报考</span>
              </label>
              <button type="button" className="btn btn-primary" onClick={runDiagnose}>生成方向诊断</button>
            </div>
          </FrameSection>

          <FrameSection title="诊断结果">
            {!diagResult ? (
              <Empty>选择左侧偏好后生成专属赛道与卷种建议。</Empty>
            ) : (
              <div className="stack-sm">
                <div className="row wrap">
                  <Pill tone="primary">{diagResult.degree_label}</Pill>
                  <Pill tone="warning">{diagResult.recommended_math_label}</Pill>
                  <Pill>{diagResult.recommended_eng_type === "eng1" ? "英语一" : "英语二"}</Pill>
                </div>
                <div className="small">{diagResult.degree_reason}</div>
                <div className="small muted">跨考风险：{diagResult.cross_exam_risk}</div>
                <div className="card-inner stack-sm small">
                  {(diagResult.action_plan ?? []).map((step: string, idx: number) => (
                    <div key={idx}>{idx + 1}. {step}</div>
                  ))}
                </div>
                <button type="button" className="btn btn-primary btn-sm" onClick={applyDiagToProfile}>
                  一键同步推荐卷种到个人资料
                </button>
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="macro-sub" id="schools" active={tab === "schools"}>
        <div className="stack">
          <search>
            <div className="row wrap">
              <select className="select" style={{ width: 130 }} value={zone} onChange={(e) => setZone(e.target.value)}>
                <option value="">全部地区</option>
                <option value="A">A 区</option>
                <option value="B">B 区</option>
              </select>
              <select className="select" style={{ width: 160 }} value={mathType} onChange={(e) => setMathType(e.target.value)}>
                <option value="">全部数学类型</option>
                <option value="math1">数学一</option>
                <option value="math2">数学二</option>
                <option value="math3">数学三</option>
                <option value="math396">396 经济联考</option>
              </select>
              <button type="button" className="btn btn-sm" onClick={loadMoreSchools}>
                载入更多参考院校
              </button>
              <span className="small muted">已选 PK {pkCodes.length}/4 所</span>
            </div>
          </search>

          {sLoading ? <Loading /> : sError ? <ErrorNotice message={sError} onRetry={reloadSchools} /> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>PK</th>
                    <th>院校</th>
                    <th>地区</th>
                    <th>近年分数线</th>
                    <th>统招(不含推免)</th>
                    <th>数据出处</th>
                    <th>锁定志愿</th>
                  </tr>
                </thead>
                <tbody>
                  {schools.map((s) => {
                    const fact = s.latest_fact ?? s.offerings?.[0]?.facts?.[0] ?? {};
                    return (
                      <tr key={s.school_code}>
                        <td>
                          <input
                            type="checkbox"
                            checked={pkCodes.includes(s.school_code)}
                            onChange={() => togglePk(s.school_code)}
                            aria-label={`选择 ${s.school_name} 参与对比`}
                          />
                        </td>
                        <td><strong>{s.school_name}</strong></td>
                        <td>{s.zone} 区</td>
                        <td className="num">{fact.score_line_total ?? "--"}</td>
                        <td className="num">{fact.enroll_quota_excl_tui ?? "--"}</td>
                        <td className="small">{fact.source_ref ?? "待核实官方公告"}</td>
                        <td className="actions-row">
                          <button type="button" className="btn btn-sm" onClick={() => lockTarget(s, "reach")}>冲</button>
                          <button type="button" className="btn btn-sm" onClick={() => lockTarget(s, "match")}>稳</button>
                          <button type="button" className="btn btn-sm" onClick={() => lockTarget(s, "safe")}>保</button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {pkList.length >= 2 ? (
            <FrameSection title="院校并排 PK 对比台">
              <div className="grid-3">
                {pkList.map((s) => {
                  const fact = s.latest_fact ?? s.offerings?.[0]?.facts?.[0] ?? {};
                  return (
                    <div key={s.school_code} className="card-inner stack-sm">
                      <strong>{s.school_name}</strong>
                      <div className="small">地区：{s.zone} 区 · 热度 {s.heat_level ?? "--"}/5</div>
                      <div className="small num">院线：{fact.score_line_total ?? "--"} · 统招：{fact.enroll_quota_excl_tui ?? "--"}</div>
                      <div className="small muted">来源：{fact.source_ref ?? "请核验官方公告"}</div>
                    </div>
                  );
                })}
              </div>
            </FrameSection>
          ) : null}
        </div>
      </TabPanel>

      <TabPanel idPrefix="macro-sub" id="calib" active={tab === "calib"}>
        <div className="stack">
          <FrameSection title="动态择校校准器（四节点实测）">
            <div className="kv-grid">
              {[
                ["jul_summer", "7 月暑期前", "核验基础结业成绩，判断是否调整目标层次。"],
                ["sep_prereg", "9 月预报名", "结合强化均值与最新简章初筛院校池。"],
                ["oct_final", "10 月正式报名", "对照近 4 周成长曲线敲定最终一志愿。"],
                ["nov_mock", "11 月模考后", "识别爆冷/压分风险，调整冲刺重心。"],
              ].map(([id, t, d]) => (
                <div key={id} className="card-inner stack-sm">
                  <strong>{t}</strong>
                  <div className="small muted">{d}</div>
                  <button type="button" className="btn btn-sm" onClick={() => runCalibrate(id)}>执行校准</button>
                </div>
              ))}
            </div>
          </FrameSection>

          {calibResult ? (
            <FrameSection title={`校准结论（当前预估总分 ${calibResult.pred_score}）`}>
              <div className="stack-sm">
                {(calibResult.recommendations ?? []).map((r: any) => (
                  <div key={r.school_code} className="card-inner row-between wrap">
                    <div>
                      <strong>{r.school_name}</strong>
                      <div className="small muted">{r.reason}（来源：{r.source_ref}）</div>
                    </div>
                    <Pill tone={r.action === "维持" ? "success" : r.action === "降档求稳" ? "danger" : "warning"}>
                      {r.action}
                    </Pill>
                  </div>
                ))}
              </div>
            </FrameSection>
          ) : null}
        </div>
      </TabPanel>

      <TabPanel idPrefix="macro-sub" id="plan" active={tab === "plan"}>
        <FrameSection
          title="四阶段动态规划"
          actions={
            <div className="actions-row">
              <button type="button" className="btn btn-sm" onClick={() => runReplan("conflict_week")}>
                冲突周保底压缩
              </button>
              <button type="button" className="btn btn-vermilion btn-sm" onClick={() => runReplan("meltdown")}>
                落后防崩盘重排
              </button>
            </div>
          }
        >
          {plans.length === 0 ? (
            <Empty>暂无阶段规划数据。</Empty>
          ) : (
            <div className="grid-2">
              {plans.map((p) => (
                <div key={p.id ?? p.stage_name} className="card-inner stack-sm">
                  <div className="row-between">
                    <strong>{p.stage_name}</strong>
                    <Pill tone={p.is_active ? "primary" : p.status === "completed" ? "success" : undefined}>
                      {p.is_active ? "当前阶段" : p.status}
                    </Pill>
                  </div>
                  <div className="small muted">阶段参考线：{p.pass_gate_score_hint ?? 65} 分（仅提醒）</div>
                  <div className="small muted">{p.note}</div>
                  {!p.is_active ? (
                    <div>
                      <button type="button" className="btn btn-sm" onClick={() => runReplan("switch_stage", p.id)}>
                        切换到此阶段
                      </button>
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="macro-sub" id="affairs" active={tab === "affairs"}>
        <div className="stack">
          <div className="grid-2">
            <FrameSection
              title="阶段过关微考核"
              actions={<button type="button" className="btn btn-primary btn-sm" onClick={startGate}>开始限时微测</button>}
            >
              {!gatePaper ? (
                <Empty>点击右上角开始 3 题阶段过关检测，低于建议分仅生成补短板专项包。</Empty>
              ) : (
                <div className="stack-sm">
                  {gatePaper.questions.map((q: any) => (
                    <div key={q.id} className="card-inner stack-sm">
                      <strong className="small">{q.stem}</strong>
                      <div className="chips">
                        {q.options.map((opt: string) => (
                          <button
                            key={opt}
                            type="button"
                            className={`btn btn-sm${gateAnswers[q.id] === opt ? " btn-primary" : ""}`}
                            onClick={() => setGateAnswers((p) => ({ ...p, [q.id]: opt }))}
                          >
                            {opt}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                  <button type="button" className="btn btn-primary" onClick={submitGate}>交卷评分</button>
                  {gateResult ? (
                    <div className="card-inner is-subtle small stack-sm">
                      <strong>得分：{gateResult.score} 分（{gateResult.correct}/{gateResult.total}）</strong>
                      {(gateResult.remedial_plan ?? []).map((line: string, i: number) => (
                        <div key={i}>• {line}</div>
                      ))}
                    </div>
                  ) : null}
                </div>
              )}
            </FrameSection>

            <FrameSection title="考务关键日历">
              {milestones.length === 0 ? (
                <Empty>暂无考务节点。</Empty>
              ) : (
                <div className="timeline">
                  {milestones.map((m, idx) => (
                    <div key={m.id} className={`timeline-item${idx === 0 ? " vermilion" : ""}`}>
                      <div className="row-between">
                        <strong>{m.phase_name}</strong>
                        <Pill tone={idx === 0 ? "danger" : "primary"}>{m.event_date}</Pill>
                      </div>
                      <div className="small muted" style={{ marginTop: 4 }}>
                        来源：{m.source_ref || "研招网年度公告"}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </FrameSection>
          </div>

          <FrameSection
            title="9 月新旧大纲逐行对比器"
            actions={<button type="button" className="btn btn-primary btn-sm" onClick={runDiff}>运行对比</button>}
          >
            <div className="grid-2">
              <textarea className="textarea" rows={4} placeholder="留空自动载入 2026 示范大纲" value={oldSyl} onChange={(e) => setOldSyl(e.target.value)} />
              <textarea className="textarea" rows={4} placeholder="留空自动载入 2027 示范大纲" value={newSyl} onChange={(e) => setNewSyl(e.target.value)} />
            </div>
            {diffResult ? (
              <div className="stack-sm" style={{ marginTop: 10 }}>
                <div className="chips">
                  <Pill tone="success">新增 {diffResult.summary.added}</Pill>
                  <Pill tone="warning">调整 {diffResult.summary.modified}</Pill>
                  <Pill tone="danger">删减 {diffResult.summary.removed}</Pill>
                </div>
                {diffResult.changes.filter((c: any) => c.kind !== "same").map((c: any, idx: number) => (
                  <div key={idx} className="card-inner small">
                    <div className="muted">旧：{c.old || "（无）"}</div>
                    <div><strong>新：{c.new || "（已删）"}</strong></div>
                  </div>
                ))}
              </div>
            ) : null}
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
