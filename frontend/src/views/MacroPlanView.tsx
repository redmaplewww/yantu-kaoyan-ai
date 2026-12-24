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

  const schoolsUrl = `/api/schools?zone=${encodeURIComponent(zone)}&math_type=${encodeURIComponent(mathType)}`;
  const { data: schoolData, loading: sLoading, error: sError, reload: reloadSchools } =
    useResource<Record<string, any>>(() => api.get(schoolsUrl), [schoolsUrl]);
  const { data: planData } = useResource<Record<string, any>>(() => api.get("/api/macro/plan"), []);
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
      await api.post("/api/schools/target", {
        school_code: school.school_code,
        major_code: school.major_code ?? school.offerings?.[0]?.major_code ?? "085405",
        tier,
        target_score: Number(school.latest_fact?.score_line_total ?? 350) + 10,
      });
      setNotice(`已将 ${school.school_name} 设为「${tier === "reach" ? "冲刺" : tier === "safe" ? "保底" : "稳妥"}」志愿`);
    } catch (e: any) {
      setNotice(e?.message || "锁定志愿失败");
    }
  };

  const pkList = schools.filter((s) => pkCodes.includes(s.school_code));

  return (
    <div className="view">
      <div className="view-head">
        <h2>择校与规划</h2>
        <TutorActionButton
          role="planner"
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
        <FrameSection title="专业选择与方向诊断框架">
          <div className="grid-3">
            <div className="card-inner stack-sm">
              <strong>学硕 vs 专硕对比</strong>
              <div className="small muted">综合学制、学费、奖助学金、数学英语卷种难度、直博路径与实习时间评估。</div>
            </div>
            <div className="card-inner stack-sm">
              <strong>396 / 199 / 不考数学分流</strong>
              <div className="small muted">为数学基础薄弱考生识别经济类联考、管理类联考及两门专业课替代赛道。</div>
            </div>
            <div className="card-inner stack-sm">
              <strong>跨考可行性评估</strong>
              <div className="small muted">评估先修课程缺口、复试加试科目及本科背景隐性要求。</div>
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="macro-sub" id="schools" active={tab === "schools"}>
        <div className="stack">
          <search>
            <div className="row wrap">
              <select className="select" style={{ width: 140 }} value={zone} onChange={(e) => setZone(e.target.value)}>
                <option value="">全部地区</option>
                <option value="A">A 区</option>
                <option value="B">B 区</option>
              </select>
              <select className="select" style={{ width: 160 }} value={mathType} onChange={(e) => setMathType(e.target.value)}>
                <option value="">全部数学类型</option>
                <option value="math1">数学一</option>
                <option value="math2">数学二</option>
                <option value="math3">数学三</option>
              </select>
              <span className="small muted">勾选 2-4 所院校可展开并排 PK（已选 {pkCodes.length} 所）</span>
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
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {schools.map((s) => {
                    const fact = s.latest_fact ?? s.facts?.[0] ?? {};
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
                          <button type="button" className="btn btn-sm" onClick={() => lockTarget(s, "match")}>设为稳妥</button>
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
                  const fact = s.latest_fact ?? s.facts?.[0] ?? {};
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
        <FrameSection title="动态择校校准器（四节点）">
          <div className="kv-grid">
            {[
              ["7 月暑期前", "核验基础结业成绩，判断是否需要调整目标层次。"],
              ["9 月预报名", "结合强化均值与最新招生简章初筛院校池。"],
              ["10 月正式报名", "对照近 4 周成长曲线敲定最终一志愿。"],
              ["11 月模考后", "识别爆冷/压分风险，调整冲刺重心与备选方案。"],
            ].map(([t, d]) => (
              <div key={t} className="card-inner">
                <strong>{t}</strong>
                <div className="small muted">{d}</div>
              </div>
            ))}
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="macro-sub" id="plan" active={tab === "plan"}>
        <FrameSection
          title="四阶段动态规划"
          actions={
            <TutorActionButton
              role="planner"
              domain="macro_policy"
              prompt="若我最近连续 3 天完成率偏低，请给出不堆砌逾期任务的保底重排方案。"
              label="模拟落后重排"
            />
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
                  <div className="small muted">阶段参考线：{p.pass_gate_score_hint ?? 65} 分</div>
                  <div className="small muted">{p.note}</div>
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="macro-sub" id="affairs" active={tab === "affairs"}>
        <FrameSection title="考务日历与关键节点核验">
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
      </TabPanel>
    </div>
  );
}
