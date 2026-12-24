import { useState } from "react";
import { api, exportDownloadUrl } from "../api";
import { useResource } from "../useResource";
import {
  Disclosure,
  Empty,
  ErrorNotice,
  FormulaBlock,
  FrameSection,
  Loading,
  ModalDialog,
  Pill,
  SegmentedControl,
  StrikeDots,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const MATH_SCOPE_OPTIONS = [
  { id: "math1", label: "数一" },
  { id: "math2", label: "数二" },
  { id: "math3", label: "数三" },
  { id: "math396", label: "396" },
  { id: "math199", label: "199" },
];

const MATH_SUB_TABS = [
  { id: "explain", label: "分层知识点讲解" },
  { id: "errors", label: "错题收集与断点诊所" },
  { id: "variants", label: "针对性三阶变式" },
  { id: "feynman", label: "费曼讲题与追问台" },
  { id: "radar", label: "考纲查漏补缺雷达" },
  { id: "calc", label: "计算力特训与资料导出" },
];

const STATE_LABEL: Record<string, string> = {
  mastered: "已掌握",
  learning: "巩固中",
  degraded: "待抢修",
  unseen: "未开始",
};

const EIGHT_CAUSES = [
  "@math_domain_bound",
  "@math_limit_equiv",
  "@math_coord_bound",
  "@math_aux_construct",
  "@math_calc_precision",
  "@math_concept_blur",
  "@math_strategy_slow",
  "@major_rubric_miss",
];

const CAUSE_LABELS: Record<string, string> = {
  "@math_domain_bound": "定义域/分母为零",
  "@math_limit_equiv": "等价/洛必达前提",
  "@math_coord_bound": "定限与雅可比",
  "@math_aux_construct": "辅助函数构造",
  "@math_calc_precision": "粗心计算/符号",
  "@math_concept_blur": "概念混淆",
  "@math_strategy_slow": "巧法缺失超时",
  "@major_rubric_miss": "步骤漏写",
};

export default function MathWorkshopView() {
  const [scope, setScope] = useState("math2");
  const [tab, setTab] = useState("errors");
  const [explainTier, setExplainTier] = useState("intuitive");
  const [explainNodeId, setExplainNodeId] = useState("default");
  const [explainContent, setExplainContent] = useState<any>(null);

  const [errOpen, setErrOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [exportAns, setExportAns] = useState(true);
  const [exportVar, setExportVar] = useState(true);

  const [ocrRaw, setOcrRaw] = useState("");
  const [stem, setStem] = useState("");
  const [wrongStep, setWrongStep] = useState("");
  const [bpText, setBpText] = useState("");
  const [pickedCauses, setPickedCauses] = useState<string[]>([]);

  const [feynmanText, setFeynmanText] = useState("");
  const [feynmanNodeId, setFeynmanNodeId] = useState("");
  const [feynmanMode, setFeynmanMode] = useState("concept");
  const [feynmanScore, setFeynmanScore] = useState<any>(null);

  const [warmupItems, setWarmupItems] = useState<any[]>([]);
  const [warmupAns, setWarmupAns] = useState<Record<string, string>>({});
  const [warmupRes, setWarmupRes] = useState<any>(null);

  const [quizOpen, setQuizOpen] = useState(false);
  const [quizData, setQuizData] = useState<any>(null);
  const [quizAns, setQuizAns] = useState<Record<string, string>>({});

  const [notice, setNotice] = useState("");

  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get(`/api/math/workspace?math_type=${encodeURIComponent(scope)}`),
    [scope],
  );

  const loadExplain = async (nid: string) => {
    setExplainNodeId(nid);
    try {
      const res = await api.get<any>(`/api/math/explain?node_id=${encodeURIComponent(nid)}`);
      setExplainContent(res);
    } catch {
      /* 保留默认 */
    }
  };

  const runOcrSplit = async () => {
    if (!ocrRaw.trim()) return;
    try {
      const res = await api.post<any>("/api/ocr/parse", { raw_text: ocrRaw.trim() });
      setStem(res.stem_md || "");
      setWrongStep(res.user_wrong_process || "");
      setBpText(res.breakpoint_diagnosis || "");
      setPickedCauses((res.error_causes ?? []).map((c: any) => c.cluster).filter(Boolean));
      setNotice("已完成题干与手写错步自动分离，请核对后保存");
    } catch (e: any) {
      setNotice(e?.message || "分离失败");
    }
  };

  const submitError = async () => {
    if (!stem.trim()) return;
    try {
      await api.post("/api/math/errors", {
        subject: "math",
        node_id: data?.nodes?.[0]?.node_id ?? null,
        stem_md: stem.trim(),
        user_wrong_process: wrongStep.trim(),
        breakpoint_diagnosis: bpText.trim() || "断点待细化",
        error_causes: pickedCauses,
      });
      setOcrRaw("");
      setStem("");
      setWrongStep("");
      setBpText("");
      setPickedCauses([]);
      setErrOpen(false);
      setNotice("错题已收录并自动生成 L1/L2/L3 三阶变式题");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "录入失败");
    }
  };

  const submitDrill = async (drillId: string, correct: boolean) => {
    try {
      const res = await api.post<any>("/api/math/drills/submit", { drill_id: drillId, is_correct: correct });
      setNotice(correct ? `已答对，三振出狱 ${res.strike_pass_count}/${res.streak_required}` : "已记错，将在复习周期内重新推送");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  const regenVariants = async (errorId: string) => {
    try {
      await api.post(`/api/math/errors/${encodeURIComponent(errorId)}/variants`, {});
      setNotice("已补充一组新的 L1/L2/L3 变式题");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "生成失败");
    }
  };

  const submitFeynman = async () => {
    if (!feynmanText.trim()) return;
    try {
      const res = await api.post<any>("/api/math/feynman/submit", {
        node_id: feynmanNodeId || data?.nodes?.[0]?.node_id || null,
        mode: feynmanMode,
        transcript: feynmanText.trim(),
      });
      setFeynmanScore(res.score);
      setFeynmanText("");
      setNotice("费曼讲解已评分并更新考点掌握记录");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  const startVoiceDictation = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      setNotice("当前浏览器不支持原生语音识别，可直接使用键盘输入");
      return;
    }
    const rec = new SR();
    rec.lang = "zh-CN";
    rec.onresult = (ev: any) => {
      const t = ev.results?.[0]?.[0]?.transcript || "";
      setFeynmanText((prev) => (prev ? `${prev} ${t}` : t));
    };
    rec.onerror = () => setNotice("语音识别未捕获声音，请重试或键入");
    rec.start();
    setNotice("正在聆听，请口述你的解题思路…");
  };

  const loadWarmup = async () => {
    try {
      const res = await api.get<any>(`/api/math/calc-warmup?math_type=${encodeURIComponent(scope)}`);
      setWarmupItems(res.items ?? []);
      setWarmupAns({});
      setWarmupRes(null);
    } catch (e: any) {
      setNotice(e?.message || "载入热身失败");
    }
  };

  const submitWarmup = async () => {
    try {
      const res = await api.post<any>("/api/math/calc-warmup/submit", { answers: warmupAns });
      setWarmupRes(res);
    } catch (e: any) {
      setNotice(e?.message || "批改失败");
    }
  };

  const openNodeQuiz = async (nodeId: string) => {
    try {
      const res = await api.get<any>(`/api/math/radar-quiz?node_id=${encodeURIComponent(nodeId)}`);
      setQuizData(res);
      setQuizAns({});
      setQuizOpen(true);
    } catch (e: any) {
      setNotice(e?.message || "载入微测失败");
    }
  };

  const submitNodeQuiz = async () => {
    if (!quizData) return;
    try {
      const res = await api.post<any>("/api/math/radar-quiz/submit", {
        node_id: quizData.node_id,
        answers: quizAns,
      });
      setQuizOpen(false);
      setNotice(`微测完成：正确 ${res.correct}/${res.total}，已更新掌握度为「${STATE_LABEL[res.state] ?? res.state}」`);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交微测失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载数学工坊…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;

  const nodes: any[] = data?.nodes ?? [];
  const errors: any[] = data?.errors ?? [];
  const drills: any[] = errors.flatMap((e) => e.variants ?? e.drills ?? []);
  const feynmanLogs: any[] = data?.feynman_sessions ?? [];

  const curLatex = explainContent?.latex ?? "\\lim_{x\\to 0}\\frac{e^x - 1 - x - ax^2}{x^3} = b";
  const curText =
    explainTier === "intuitive"
      ? explainContent?.intuitive ?? "泰勒展开就是用多项式去贴合曲线，低阶项如果没抵消干净，除以高阶 x³ 一定会趋于无穷。"
      : explainTier === "standard"
        ? explainContent?.standard ?? "将 e^x 展开至 x³ 项并逐项比较系数，先令 x² 系数 1/2 - a = 0 得 a = 1/2，再读出 b = 1/6。"
        : explainContent?.advanced ?? "对比洛必达与泰勒适用边界，若分子含三角复合且高阶导繁琐，优先泰勒通法。";

  return (
    <div className="view">
      <div className="view-head">
        <h2>数学工坊</h2>
        <div className="actions-row">
          <SegmentedControl options={MATH_SCOPE_OPTIONS} value={scope} onChange={setScope} label="数学卷种" />
          <button type="button" className="btn btn-primary btn-sm" onClick={() => setErrOpen(true)}>
            录入错题
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setExportOpen(true)}>
            导出错题卷
          </button>
        </div>
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
        </div>
      ) : null}

      <Tabs idPrefix="math-sub" tabs={MATH_SUB_TABS} value={tab} onChange={setTab} label="数学工坊模块" />

      <TabPanel idPrefix="math-sub" id="explain" active={tab === "explain"}>
        <FrameSection
          title="分层知识点讲解"
          actions={
            <div className="actions-row">
              <select className="select" style={{ width: 200 }} value={explainNodeId} onChange={(e) => loadExplain(e.target.value)}>
                <option value="default">核心示范：含参极限泰勒展开</option>
                {nodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>{n.node_title}</option>
                ))}
              </select>
              <SegmentedControl
                options={[
                  { id: "intuitive", label: "小白直觉" },
                  { id: "standard", label: "考纲标准" },
                  { id: "advanced", label: "压轴拔高" },
                ]}
                value={explainTier}
                onChange={setExplainTier}
                label="讲解深度"
              />
            </div>
          }
        >
          <div className="stack">
            <FormulaBlock latex={curLatex} />
            <div className="card-inner is-subtle">
              <strong>
                {explainTier === "intuitive" ? "几何与直觉图像" : explainTier === "standard" ? "严格推导与前提核查" : "通法与巧法边界对比"}
              </strong>
              <p className="small muted" style={{ marginTop: 6 }}>{curText}</p>
            </div>
            <div>
              <TutorActionButton
                role="math_tutor"
                domain={scope}
                prompt="请对比当前考点的通法与选填巧法，并标出各自适用陷阱。"
                label="问一题多解"
                variant="primary"
              />
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="errors" active={tab === "errors"}>
        {errors.length === 0 ? (
          <Empty>暂无错题，点击右上角「录入错题」开始诊断。</Empty>
        ) : (
          <div className="stack-sm">
            {errors.map((err) => (
              <article key={err.error_id} className="error-card">
                <div className="row-between wrap">
                  <div className="row">
                    <span className="tag">{err.node_id ?? scope}</span>
                    {err.status === "graduated" ? <Pill tone="success">已毕业</Pill> : null}
                  </div>
                  <div className="actions-row">
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => regenVariants(err.error_id)}>
                      再出变式
                    </button>
                    <StrikeDots passed={Number(err.strike_pass_count ?? 0)} total={3} label="出狱" />
                  </div>
                </div>
                <div className="error-stem">{err.stem_md}</div>
                {err.user_wrong_process ? <div className="small muted">错误草稿：{err.user_wrong_process}</div> : null}
                {err.breakpoint_diagnosis ? (
                  <div className="breakpoint-callout">
                    <strong>断点诊断：</strong>{err.breakpoint_diagnosis}
                  </div>
                ) : null}
                <Disclosure summary="查看分步提示与标准解析">
                  <div className="small">{err.correct_solution_md || "待补充解析"}</div>
                </Disclosure>
              </article>
            ))}
          </div>
        )}
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="variants" active={tab === "variants"}>
        <FrameSection title="针对性三阶变式题">
          {drills.length === 0 ? (
            <Empty>暂未生成变式题，可在错题本中点击「再出变式」。</Empty>
          ) : (
            <div className="stack-sm">
              {drills.map((d: any) => {
                const isL3 = String(d.tier).startsWith("L3");
                const isL2 = String(d.tier).startsWith("L2");
                return (
                  <div key={d.drill_id} className="card-inner stack-sm">
                    <div className="row-between">
                      <Pill tone={isL3 ? "danger" : isL2 ? "warning" : "primary"}>{d.tier}</Pill>
                      <span className="small muted">{d.user_result || "待作答"}</span>
                    </div>
                    <div className="small">{d.question_md}</div>
                    <div className="actions-row">
                      <button type="button" className="btn btn-success btn-sm" onClick={() => submitDrill(d.drill_id, true)}>
                        独立做对
                      </button>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => submitDrill(d.drill_id, false)}>
                        卡住 / 做错
                      </button>
                    </div>
                    <Disclosure summary="查看答案与解析">
                      <div className="small">{d.answer_md} · {d.analysis_md}</div>
                    </Disclosure>
                  </div>
                );
              })}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="feynman" active={tab === "feynman"}>
        <FrameSection
          title="费曼讲题与较真追问台"
          actions={
            <div className="actions-row">
              <button type="button" className="btn btn-sm" onClick={startVoiceDictation}>语音口述</button>
              <TutorActionButton
                role="feynman_challenger"
                domain={scope}
                blind_preset="feynman_challenger"
                prompt="请扮演较真学生，就罗尔定理闭区间连续这个前提向我提出一个反例追问。"
                label="触发反例追问"
                variant="primary"
              />
            </div>
          }
        >
          <div className="stack-sm">
            <div className="form-grid-2">
              <select className="select" value={feynmanNodeId} onChange={(e) => setFeynmanNodeId(e.target.value)}>
                <option value="">选择当前讲解考点</option>
                {nodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>{n.node_title}</option>
                ))}
              </select>
              <select className="select" value={feynmanMode} onChange={(e) => setFeynmanMode(e.target.value)}>
                <option value="concept">讲概念与适用前提</option>
                <option value="problem">讲错题卡壳突破口</option>
              </select>
            </div>
            <textarea
              className="textarea"
              rows={4}
              placeholder="用自己的话讲清概念、前提与反例"
              value={feynmanText}
              onChange={(e) => setFeynmanText(e.target.value)}
            />
            <div>
              <button type="button" className="btn btn-primary" onClick={submitFeynman}>提交费曼讲解</button>
            </div>
            {feynmanScore ? (
              <div className="card-inner is-subtle small">
                本轮得分：<strong>总评 {feynmanScore.total}</strong>（正确性 {feynmanScore.correctness} / 清晰度 {feynmanScore.clarity} / 真实理解 {feynmanScore.authenticity}）
              </div>
            ) : null}
            {feynmanLogs.map((log: any, idx: number) => (
              <div key={log.id ?? idx} className="card-inner is-subtle small stack-sm">
                <div><strong>讲解记录：</strong>{log.transcript}</div>
                {log.challenger_question ? <div className="breakpoint-callout">追问：{log.challenger_question}</div> : null}
              </div>
            ))}
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="radar" active={tab === "radar"}>
        <div className="stack">
          <FrameSection title="考纲掌握度热力矩阵（点击任意节点开启微测）">
            {nodes.length === 0 ? (
              <Empty>暂无考纲节点。</Empty>
            ) : (
              <div className="heat-grid">
                {nodes.map((n) => (
                  <button
                    key={n.node_id}
                    type="button"
                    className={`heat-node state-${n.state ?? "unseen"}`}
                    style={{ textAlign: "left", cursor: "pointer" }}
                    onClick={() => openNodeQuiz(n.node_id)}
                  >
                    <div className="tiny muted">{n.chapter_title}</div>
                    <div className="heat-node-title">{n.node_title}</div>
                    <div className="heat-node-meta">
                      <span>{STATE_LABEL[n.state] ?? n.state}</span>
                      <span>{Math.round((n.accuracy_rate ?? 0) * 100)}%</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="calc" active={tab === "calc"}>
        <div className="grid-2">
          <FrameSection
            title="每日 10 分钟计算力热身"
            actions={<button type="button" className="btn btn-primary btn-sm" onClick={loadWarmup}>生成热身题</button>}
          >
            {warmupItems.length === 0 ? (
              <div className="stack-sm">
                <FormulaBlock latex="\int x\,e^{2x}\,dx" />
                <div className="small muted">点击右上角生成适合当前卷种的交互计算热身题。</div>
              </div>
            ) : (
              <div className="stack-sm">
                {warmupItems.map((it) => (
                  <div key={it.id} className="card-inner stack-sm">
                    <div className="small"><strong>{it.prompt}</strong></div>
                    <FormulaBlock latex={it.latex} />
                    <input
                      className="input"
                      placeholder="填写结果"
                      value={warmupAns[it.id] ?? ""}
                      onChange={(e) => setWarmupAns((p) => ({ ...p, [it.id]: e.target.value }))}
                    />
                  </div>
                ))}
                <button type="button" className="btn btn-primary" onClick={submitWarmup}>提交判分</button>
                {warmupRes ? (
                  <div className="card-inner is-subtle small stack-sm">
                    <strong>正确率：{warmupRes.accuracy}%（{warmupRes.correct}/{warmupRes.total}）</strong>
                    {(warmupRes.details ?? []).map((d: any) => (
                      <div key={d.id}>{d.ok ? "正确" : `待订正（标准：${d.expected}）`} · {d.hint}</div>
                    ))}
                  </div>
                ) : null}
              </div>
            )}
          </FrameSection>
          <FrameSection title="纸质资料导出">
            <div className="stack-sm">
              <div className="card-inner is-subtle small muted">
                支持导出无答案错题自测卷、独立断点解析卷与公式/熟词/帽子题口袋卡。
              </div>
              <div className="actions-row wrap">
                <a className="btn btn-primary btn-sm" href={exportDownloadUrl("/api/export/error-paper?subject=math&format=docx")} download>
                  下载错题卷 DOCX
                </a>
                <a className="btn btn-sm" href={exportDownloadUrl("/api/export/error-paper?subject=math&format=html")} target="_blank" rel="noreferrer">
                  打开打印版
                </a>
                <a className="btn btn-sm" href={exportDownloadUrl("/api/export/pocket-cards?format=docx")} download>
                  口袋背诵卡 DOCX
                </a>
              </div>
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <ModalDialog
        open={errOpen}
        onClose={() => setErrOpen(false)}
        title="录入数学错题（支持混合草稿自动分离）"
        actions={
          <>
            <button type="button" className="btn" onClick={() => setErrOpen(false)}>取消</button>
            <button type="button" className="btn btn-primary" onClick={submitError}>保存并生成变式</button>
          </>
        }
      >
        <div className="stack-sm">
          <div className="card-inner is-subtle stack-sm">
            <textarea className="textarea" rows={2} placeholder="粘贴拍照 OCR 或混合题干与错解（如：题干… 我的步骤：…）" value={ocrRaw} onChange={(e) => setOcrRaw(e.target.value)} />
            <div><button type="button" className="btn btn-sm" onClick={runOcrSplit}>自动分离题干与错步</button></div>
          </div>
          <label className="field"><span>题干</span><textarea className="textarea" rows={2} value={stem} onChange={(e) => setStem(e.target.value)} /></label>
          <label className="field"><span>我的错误步骤</span><textarea className="textarea" rows={2} value={wrongStep} onChange={(e) => setWrongStep(e.target.value)} /></label>
          <label className="field"><span>断点诊断</span><input className="input" value={bpText} onChange={(e) => setBpText(e.target.value)} /></label>
          <div className="chips">
            {EIGHT_CAUSES.map((cid) => {
              const active = pickedCauses.includes(cid);
              return (
                <button
                  key={cid}
                  type="button"
                  className={`btn btn-sm${active ? " btn-primary" : ""}`}
                  onClick={() => setPickedCauses((p) => (active ? p.filter((x) => x !== cid) : [...p, cid]))}
                >
                  {CAUSE_LABELS[cid]}
                </button>
              );
            })}
          </div>
        </div>
      </ModalDialog>

      <ModalDialog
        open={exportOpen}
        onClose={() => setExportOpen(false)}
        title="导出纸质错题卷"
        actions={
          <>
            <a
              className="btn"
              href={exportDownloadUrl(`/api/export/error-paper?subject=math&include_answers=${exportAns}&include_variants=${exportVar}&format=html`)}
              target="_blank"
              rel="noreferrer"
              onClick={() => setExportOpen(false)}
            >
              A4 打印版
            </a>
            <a
              className="btn btn-primary"
              href={exportDownloadUrl(`/api/export/error-paper?subject=math&include_answers=${exportAns}&include_variants=${exportVar}&format=docx`)}
              download
              onClick={() => setExportOpen(false)}
            >
              下载 DOCX
            </a>
          </>
        }
      >
        <div className="stack-sm small">
          <label className="row"><input type="checkbox" checked readOnly />生成无答案做题版（预留草稿空白）</label>
          <label className="row"><input type="checkbox" checked={exportAns} onChange={(e) => setExportAns(e.target.checked)} />分页附带独立错因解析版</label>
          <label className="row"><input type="checkbox" checked={exportVar} onChange={(e) => setExportVar(e.target.checked)} />包含关联变式热身题</label>
        </div>
      </ModalDialog>

      <ModalDialog
        open={quizOpen}
        onClose={() => setQuizOpen(false)}
        title={`考点微测：${quizData?.node_title ?? ""}`}
        actions={
          <>
            <button type="button" className="btn" onClick={() => setQuizOpen(false)}>取消</button>
            <button type="button" className="btn btn-primary" onClick={submitNodeQuiz}>交卷更新掌握度</button>
          </>
        }
      >
        <div className="stack-sm">
          {(quizData?.questions ?? []).map((q: any) => (
            <div key={q.id} className="card-inner stack-sm">
              <strong className="small">{q.stem}</strong>
              <div className="chips">
                {q.options.map((opt: string) => (
                  <button
                    key={opt}
                    type="button"
                    className={`btn btn-sm${quizAns[q.id] === opt ? " btn-primary" : ""}`}
                    onClick={() => setQuizAns((p) => ({ ...p, [q.id]: opt }))}
                  >
                    {opt}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </ModalDialog>
    </div>
  );
}
