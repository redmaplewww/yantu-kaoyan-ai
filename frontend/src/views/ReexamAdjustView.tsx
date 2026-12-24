import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import {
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

const REEXAM_TABS = [
  { id: "estimate", label: "考后三档估分与研判" },
  { id: "interview", label: "复试简历与导师 50 问" },
  { id: "oral", label: "复试英语口语与听力" },
  { id: "adjust", label: "导师套磁与调剂参谋" },
];

export default function ReexamAdjustView() {
  const [tab, setTab] = useState("estimate");
  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/reexam/workspace"),
    [],
  );

  const [estMath, setEstMath] = useState("115");
  const [estEng, setEstEng] = useState("74");
  const [estPol, setEstPol] = useState("68");
  const [estMajor, setEstMajor] = useState("112");
  const [notice, setNotice] = useState("");

  // 调剂硬门槛交互自查
  const [myCode, setMyCode] = useState("085405");
  const [targetCode, setTargetCode] = useState("085404");
  const [passLine, setPassLine] = useState(true);
  const [sameSubject, setSameSubject] = useState(true);

  const submitEstimate = async () => {
    try {
      await api.post("/api/exam-reexam/estimate", {
        math: Number(estMath),
        english: Number(estEng),
        politics: Number(estPol),
        major: Number(estMajor),
      });
      setNotice("已更新三档估分快照");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "保存估分失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载复试与调剂…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无复试与调剂数据。</Empty>;

  const latest = data.latest_estimate;
  const bands = latest?.bands ?? {};
  const resumeSections: any[] = data.resume_template?.sections ?? [];
  const interviewQs: any[] = data.interview_questions ?? data.pressure_questions ?? [];
  const oralQs: any[] = data.oral_questions ?? [];
  const etiquette: any[] = data.etiquette_rules ?? [];
  const adjustRules: any[] = data.adjustment_rules ?? [];
  const baselineFacts: any[] = data.baseline_facts ?? [];

  const codePrefixMatch = myCode.trim().slice(0, 4) === targetCode.trim().slice(0, 4) && myCode.trim().length >= 4;
  const adjEligible = passLine && sameSubject && codePrefixMatch;

  return (
    <div className="view">
      <div className="view-head">
        <h2>复试与调剂</h2>
        <TutorActionButton
          role="reexam_interviewer"
          domain="reexam_adjust"
          prompt="请模拟研究生导师对我进行一轮压力面试，先针对我的跨考动机和本科毕业设计提出 3 个追问。"
          label="模拟导师面试"
          variant="primary"
        />
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>
            关闭
          </button>
        </div>
      ) : null}

      <Tabs idPrefix="reexam" tabs={REEXAM_TABS} value={tab} onChange={setTab} label="复试与调剂模块" />

      <TabPanel idPrefix="reexam" id="estimate" active={tab === "estimate"}>
        <div className="stack">
          <div className="metrics-row">
            <Metric label="保守估分" value={bands.conservative ?? "--"} />
            <Metric label="中性估分" value={bands.neutral ?? latest?.total ?? "--"} accent />
            <Metric label="乐观估分" value={bands.optimistic ?? "--"} />
          </div>
          <FrameSection title="录入各科回忆估分">
            <div className="form-grid-3">
              <label className="field"><span>数学</span><input className="input num" type="number" value={estMath} onChange={(e) => setEstMath(e.target.value)} /></label>
              <label className="field"><span>英语</span><input className="input num" type="number" value={estEng} onChange={(e) => setEstEng(e.target.value)} /></label>
              <label className="field"><span>政治</span><input className="input num" type="number" value={estPol} onChange={(e) => setEstPol(e.target.value)} /></label>
              <label className="field"><span>专业课</span><input className="input num" type="number" value={estMajor} onChange={(e) => setEstMajor(e.target.value)} /></label>
              <div className="actions-row" style={{ alignItems: "flex-end" }}>
                <button type="button" className="btn btn-primary" onClick={submitEstimate}>生成三档估分</button>
              </div>
            </div>
            {latest?.disclaimer ? <div className="small muted" style={{ marginTop: 10 }}>{latest.disclaimer}</div> : null}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="reexam" id="interview" active={tab === "interview"}>
        <div className="grid-2">
          <FrameSection title="学术简历结构模板">
            <div className="stack-sm">
              {resumeSections.map((sec, idx) => (
                <div key={idx} className="card-inner">
                  <strong>{typeof sec === "string" ? sec : sec.title ?? sec.label}</strong>
                  {typeof sec === "object" && sec.hint ? <div className="small muted">{sec.hint}</div> : null}
                </div>
              ))}
            </div>
          </FrameSection>

          <FrameSection title="导师高频深挖提问库">
            <div className="stack-sm">
              {interviewQs.map((q) => (
                <div key={q.id} className="card-inner stack-sm">
                  <div className="row-between">
                    <Pill tone="primary">{q.category}</Pill>
                    <span className="small muted">{q.source}</span>
                  </div>
                  <strong>{q.question}</strong>
                  <div className="small muted">{q.tips}</div>
                </div>
              ))}
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="reexam" id="oral" active={tab === "oral"}>
        <div className="stack">
          <FrameSection title="英文自我介绍定制（1 / 2 / 3 分钟）">
            <div className="actions-row">
              <TutorActionButton role="reexam_interviewer" domain="reexam_adjust" prompt="请帮我定制一版 1 分钟简洁版英文自我介绍。" label="定制 1 分钟版" />
              <TutorActionButton role="reexam_interviewer" domain="reexam_adjust" prompt="请帮我定制一版 2 分钟标准版英文自我介绍。" label="定制 2 分钟版" />
              <TutorActionButton role="reexam_interviewer" domain="reexam_adjust" prompt="请帮我定制一版 3 分钟完整学术版英文自我介绍。" label="定制 3 分钟版" />
            </div>
          </FrameSection>
          <FrameSection title="高频口语对练题库">
            <div className="kv-grid">
              {oralQs.map((q) => (
                <div key={q.id} className="card-inner stack-sm">
                  <Pill>{q.category}</Pill>
                  <strong>{q.question}</strong>
                  <div className="small muted">{q.hint}</div>
                </div>
              ))}
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="reexam" id="adjust" active={tab === "adjust"}>
        <div className="grid-2">
          <FrameSection title="调剂硬门槛交互自查器">
            <div className="stack-sm">
              <div className="form-grid-2">
                <label className="field"><span>一志愿专业代码</span><input className="input num" value={myCode} onChange={(e) => setMyCode(e.target.value)} /></label>
                <label className="field"><span>调剂目标专业代码</span><input className="input num" value={targetCode} onChange={(e) => setTargetCode(e.target.value)} /></label>
              </div>
              <label className="row small"><input type="checkbox" checked={passLine} onChange={(e) => setPassLine(e.target.checked)} />已过对应 A/B 区国家总分线与单科线</label>
              <label className="row small"><input type="checkbox" checked={sameSubject} onChange={(e) => setSameSubject(e.target.checked)} />初试全国统考科目相同或相近</label>
              <div className={`notice ${adjEligible ? "success" : "warning"}`}>
                {adjEligible
                  ? "初步满足常见调剂硬条件，请仍以研招网与目标校当年公告为准。"
                  : "存在硬门槛风险（专业代码前四位不匹配或未过线/科目差异），建议核对官方调剂细则。"}
              </div>
              {adjustRules.map((r) => (
                <div key={r.rule_id} className="small muted">• {r.title}：{r.detail}</div>
              ))}
            </div>
          </FrameSection>

          <FrameSection title="导师联系礼仪与参考线">
            <div className="stack-sm">
              {etiquette.map((e) => (
                <div key={e.rule_id} className="card-inner">
                  <strong>{e.title}</strong>
                  <div className="small muted">{e.detail}</div>
                </div>
              ))}
              {baselineFacts.map((b, idx) => (
                <div key={idx} className="small muted">
                  参考院校：{b.school_name}（目标 {b.target_score}）
                </div>
              ))}
            </div>
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
