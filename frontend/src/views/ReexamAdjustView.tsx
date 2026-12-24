import { useEffect, useState } from "react";
import { Download, Volume2 } from "lucide-react";
import { api, exportDownloadUrl } from "../api";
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
  const [estResult, setEstResult] = useState<any>(null);

  const [resume, setResume] = useState<any>(null);
  const [pressureQs, setPressureQs] = useState<any[]>([]);
  const [activeQ, setActiveQ] = useState("");
  const [interviewAns, setInterviewAns] = useState("");
  const [interviewEval, setInterviewEval] = useState<any>(null);

  const [introScript, setIntroScript] = useState<any>(null);

  const [mentorName, setMentorName] = useState("王");
  const [mentorDir, setMentorDir] = useState("分布式系统与智能计算");
  const [emailOut, setEmailOut] = useState<any>(null);

  const [myCode, setMyCode] = useState("085405");
  const [targetCode, setTargetCode] = useState("085404");
  const [passLine, setPassLine] = useState(true);
  const [sameSubject, setSameSubject] = useState(true);
  const [adjResult, setAdjResult] = useState<any>(null);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    api.get<any>("/api/reexam/resume").then((res) => setResume(res.resume)).catch(() => {});
  }, []);

  const submitEstimate = async () => {
    try {
      const res = await api.post<any>("/api/exam-reexam/estimate", {
        math_score: Number(estMath),
        eng_score: Number(estEng),
        pol_score: Number(estPol),
        major_score: Number(estMajor),
      });
      setEstResult(res.estimate);
      setNotice("已更新三档估分研判");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "保存估分失败");
    }
  };

  const saveResume = async () => {
    if (!resume) return;
    try {
      const res = await api.post<any>("/api/reexam/resume", { resume });
      setNotice(res.message || "学术简历已保存");
    } catch (e: any) {
      setNotice(e?.message || "保存失败");
    }
  };

  const load50Qs = async () => {
    try {
      const res = await api.get<any>("/api/reexam/pressure-questions");
      setPressureQs(res.items ?? []);
      if (res.items?.[0]) setActiveQ(res.items[0].question);
      setNotice(`已按你的背景动态生成 ${res.total ?? 50} 道导师压力追问`);
    } catch (e: any) {
      setNotice(e?.message || "生成失败");
    }
  };

  const runMockInterview = async () => {
    if (!interviewAns.trim()) return;
    try {
      const res = await api.post<any>("/api/reexam/mock-interview", {
        question: activeQ,
        answer: interviewAns.trim(),
      });
      setInterviewEval(res);
    } catch (e: any) {
      setNotice(e?.message || "评估失败");
    }
  };

  const buildOralIntro = async (minutes: number) => {
    try {
      const res = await api.post<any>("/api/reexam/oral-intro", { minutes });
      setIntroScript(res);
    } catch (e: any) {
      setNotice(e?.message || "生成失败");
    }
  };

  const speakText = (text: string) => {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utt = new SpeechSynthesisUtterance(text);
    utt.lang = "en-US";
    utt.rate = 0.95;
    window.speechSynthesis.speak(utt);
  };

  const buildEmail = async () => {
    try {
      const res = await api.post<any>("/api/reexam/outreach-email", {
        mentor_name: mentorName,
        direction: mentorDir,
        score: `${Number(estMath) + Number(estEng) + Number(estPol) + Number(estMajor)}`,
      });
      setEmailOut(res);
    } catch (e: any) {
      setNotice(e?.message || "生成失败");
    }
  };

  const runAdjustCheck = async () => {
    try {
      const res = await api.post<any>("/api/reexam/adjust-check", {
        my_code: myCode,
        target_code: targetCode,
        pass_line: passLine,
        same_subject: sameSubject,
      });
      setAdjResult(res);
    } catch (e: any) {
      setNotice(e?.message || "核查失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载复试与调剂…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无复试与调剂数据。</Empty>;

  const latest = estResult ?? data.latest_estimate;
  const bands = latest?.bands ?? {};
  const oralQs: any[] = data.oral_questions ?? [];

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
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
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
            {estResult?.verdict ? (
              <div className="card-inner is-subtle small" style={{ marginTop: 10 }}>
                <Pill tone={estResult.verdict === "稳进复试" ? "success" : "warning"}>{estResult.verdict}</Pill>{" "}
                {estResult.advice}
              </div>
            ) : null}
            {latest?.disclaimer ? <div className="small muted" style={{ marginTop: 10 }}>{latest.disclaimer}</div> : null}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="reexam" id="interview" active={tab === "interview"}>
        <div className="grid-2">
          <FrameSection
            title="学术简历编辑与导出"
            actions={
              <div className="actions-row">
                <button type="button" className="btn btn-primary btn-sm" onClick={saveResume}>保存</button>
                <a className="btn btn-sm" href={exportDownloadUrl("/api/export/resume?format=docx")} download>
                  <Download size={13} /> DOCX
                </a>
              </div>
            }
          >
            <div className="stack-sm">
              {(resume?.sections ?? []).map((sec: any, idx: number) => (
                <label key={sec.key ?? idx} className="field">
                  <span>{sec.title}</span>
                  <textarea
                    className="textarea"
                    rows={2}
                    value={sec.content ?? ""}
                    onChange={(e) => {
                      const next = [...(resume.sections ?? [])];
                      next[idx] = { ...sec, content: e.target.value };
                      setResume({ ...resume, sections: next });
                    }}
                  />
                </label>
              ))}
            </div>
          </FrameSection>

          <FrameSection
            title="个性化导师 50 问与压力面试"
            actions={<button type="button" className="btn btn-primary btn-sm" onClick={load50Qs}>生成 50 问</button>}
          >
            <div className="stack-sm">
              <select className="select" value={activeQ} onChange={(e) => setActiveQ(e.target.value)}>
                {(pressureQs.length ? pressureQs : data.interview_questions ?? []).map((q: any) => (
                  <option key={q.id} value={q.question}>[{q.category}] {q.question}</option>
                ))}
              </select>
              <textarea className="textarea" rows={4} placeholder="模拟口述回答（按情境-行动-验证-结果组织）" value={interviewAns} onChange={(e) => setInterviewAns(e.target.value)} />
              <button type="button" className="btn btn-primary btn-sm" onClick={runMockInterview}>导师追问与评分</button>
              {interviewEval ? (
                <div className="card-inner is-subtle small stack-sm">
                  <strong>总评 {interviewEval.scores.total}（清晰 {interviewEval.scores.clarity} / 证据 {interviewEval.scores.evidence} / 深度 {interviewEval.scores.depth}）</strong>
                  <div className="breakpoint-callout">追问：{interviewEval.followup_question}</div>
                  <div className="muted">{interviewEval.advice}</div>
                </div>
              ) : null}
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="reexam" id="oral" active={tab === "oral"}>
        <div className="stack">
          <FrameSection title="英文自我介绍定制（1 / 2 / 3 分钟）">
            <div className="stack-sm">
              <div className="actions-row wrap">
                {[1, 2, 3].map((m) => (
                  <button key={m} type="button" className="btn btn-primary btn-sm" onClick={() => buildOralIntro(m)}>
                    生成 {m} 分钟版
                  </button>
                ))}
                {introScript?.script_en ? (
                  <button type="button" className="btn btn-sm" onClick={() => speakText(introScript.script_en)}>
                    <Volume2 size={14} /> 试听朗读
                  </button>
                ) : null}
              </div>
              {introScript?.script_en ? (
                <div className="card-inner is-subtle stack-sm small">
                  <div className="muted">{introScript.minutes} 分钟版 · 约 {introScript.word_count} 词</div>
                  <div style={{ fontFamily: "var(--font-serif)", lineHeight: 1.75 }}>{introScript.script_en}</div>
                </div>
              ) : null}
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
              <button type="button" className="btn btn-primary btn-sm" onClick={runAdjustCheck}>执行深度核验</button>
              {adjResult ? (
                <div className="card-inner is-subtle small stack-sm">
                  <Pill tone={adjResult.eligible ? "success" : "danger"}>{adjResult.verdict}</Pill>
                  {(adjResult.issues ?? []).map((it: string, i: number) => <div key={i}>• 风险：{it}</div>)}
                  {(adjResult.warnings ?? []).map((w: string, i: number) => <div key={i} className="muted">• 提醒：{w}</div>)}
                </div>
              ) : null}
            </div>
          </FrameSection>

          <FrameSection title="导师联系邮件生成器">
            <div className="stack-sm">
              <div className="form-grid-2">
                <label className="field"><span>导师姓氏</span><input className="input" value={mentorName} onChange={(e) => setMentorName(e.target.value)} /></label>
                <label className="field"><span>关注方向</span><input className="input" value={mentorDir} onChange={(e) => setMentorDir(e.target.value)} /></label>
              </div>
              <button type="button" className="btn btn-primary btn-sm" onClick={buildEmail}>生成合规套磁邮件</button>
              {emailOut ? (
                <div className="card-inner is-subtle small stack-sm">
                  <strong>主题：{emailOut.subject}</strong>
                  <div style={{ whiteSpace: "pre-wrap" }}>{emailOut.body}</div>
                  <div className="muted">{emailOut.send_window} · 附件：{emailOut.attachment_name}</div>
                </div>
              ) : null}
            </div>
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
