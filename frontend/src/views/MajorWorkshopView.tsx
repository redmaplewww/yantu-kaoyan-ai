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

const MAJOR_TABS = [
  { id: "mode", label: "科目模式与参考书编译" },
  { id: "tree", label: "章节知识树与复习记录" },
  { id: "past", label: "目标校真题深挖" },
  { id: "dual", label: "文理双轨错题与论述代码" },
  { id: "cross", label: "跨考生零基础护航" },
];

export default function MajorWorkshopView() {
  const [tab, setTab] = useState("mode");
  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/major/workspace"),
    [],
  );
  const { data: termsData } = useResource<Record<string, any>>(() => api.get("/api/major/terms"), []);

  const [majorMode, setMajorMode] = useState("major_408");
  const [filename, setFilename] = useState("");
  const [extractMode, setExtractMode] = useState("pdf_text");
  const [contentText, setContentText] = useState("");
  const [uploadResult, setUploadResult] = useState<any>(null);

  const [pastQ, setPastQ] = useState("");
  const [pastDerive, setPastDerive] = useState<any>(null);

  const [subKind, setSubKind] = useState("major_essay");
  const [subTitle, setSubTitle] = useState("论述题或算法题演练");
  const [subInput, setSubInput] = useState("");
  const [subGrade, setSubGrade] = useState<any>(null);

  const [jargonInput, setJargonInput] = useState("");
  const [jargonRes, setJargonRes] = useState<any>(null);
  const [notice, setNotice] = useState("");

  const handleFileUpload = async (file: File | undefined) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("subject_domain", majorMode);
    fd.append("extract_mode", "auto");
    try {
      const res = await api.upload<any>("/api/kb/upload-doc", fd);
      setUploadResult(res);
      setNotice(`已解析并编译 ${file.name}（${res.compiled_nodes_count} 节点）`);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "上传解析失败");
    }
  };

  const handleCompile = async () => {
    if (!filename.trim() || !contentText.trim()) {
      setNotice("请填写资料名称与章节文本");
      return;
    }
    try {
      await api.post("/api/kb/compile-doc", {
        filename: filename.trim(),
        subject_domain: majorMode,
        extract_mode: extractMode,
        content_text: contentText.trim(),
      });
      setFilename("");
      setContentText("");
      setNotice("资料已编译进入个人知识库");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "编译失败");
    }
  };

  const updateNodeState = async (nodeId: string, state: string) => {
    try {
      await api.post("/api/major/nodes/mastery", { node_id: nodeId, state });
      reload();
    } catch (e: any) {
      setNotice(e?.message || "更新失败");
    }
  };

  const runDerive = async () => {
    if (!pastQ.trim()) return;
    try {
      const res = await api.post<any>("/api/major/past-exam/derive", { question: pastQ.trim() });
      setPastDerive(res);
    } catch (e: any) {
      setNotice(e?.message || "推导失败");
    }
  };

  const handleSubmitSub = async () => {
    if (!subInput.trim()) {
      setNotice("请先输入作答内容");
      return;
    }
    try {
      const res = await api.post<any>("/api/subjective/grade", {
        subject: subKind,
        prompt_title: subTitle.trim() || "专业课作答",
        user_input: subInput.trim(),
      });
      setSubGrade(res);
      setNotice(`已完成精批：预估 ${res.estimated_score} 分`);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  const runJargon = async () => {
    if (!jargonInput.trim()) return;
    try {
      const res = await api.post<any>("/api/major/jargon-translate", { term: jargonInput.trim() });
      setJargonRes(res);
    } catch {
      /* 忽略 */
    }
  };

  if (loading && !data) return <Loading label="正在加载专业课工坊…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无专业课工坊数据。</Empty>;

  const nodes: any[] = data.nodes ?? [];
  const imports: any[] = data.imports ?? [];
  const errors: any[] = data.errors ?? [];
  const crossPlan: any[] = data.prerequisite_plan ?? [];

  return (
    <div className="view">
      <div className="view-head">
        <h2>专业课工坊</h2>
        <TutorActionButton
          role="major_ta"
          domain={majorMode}
          prompt="请根据我的专业课范围帮我梳理本周最值得优先攻克的章节与高频考点。"
          label="请教专业课助教"
          variant="primary"
        />
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
        </div>
      ) : null}

      <Tabs idPrefix="major" tabs={MAJOR_TABS} value={tab} onChange={setTab} label="专业课工坊模块" />

      <TabPanel idPrefix="major" id="mode" active={tab === "mode"}>
        <div className="grid-2">
          <FrameSection title="上传参考书 / 讲义（支持 .txt/.md/.docx/.pdf）">
            <div className="stack-sm">
              <div className="form-grid-2">
                <label className="field">
                  <span>专业课模式</span>
                  <select className="select" value={majorMode} onChange={(e) => setMajorMode(e.target.value)}>
                    <option value="major_408">408 计算机统考</option>
                    <option value="major_312">312 心理学统考</option>
                    <option value="major_333">333 教育综合</option>
                    <option value="major_custom">院校自命题</option>
                  </select>
                </label>
                <label className="field">
                  <span>本地文件上传编译</span>
                  <input className="input" type="file" accept=".txt,.md,.docx,.pdf" onChange={(e) => handleFileUpload(e.target.files?.[0])} />
                </label>
              </div>
              {uploadResult?.perspective_notes?.length > 0 ? (
                <div className="notice warning small">
                  检测到多本参考书覆盖同一章节（{uploadResult.perspective_notes.length} 处），已并存保留不同表述供对照。
                </div>
              ) : null}
              <input className="input" placeholder="或直接输入资料名称" value={filename} onChange={(e) => setFilename(e.target.value)} />
              <select className="select" value={extractMode} onChange={(e) => setExtractMode(e.target.value)}>
                <option value="pdf_text">PDF 文本目录提取</option>
                <option value="ocr_page">逐页 OCR 文本</option>
                <option value="raw_text">粘贴讲义文本</option>
              </select>
              <textarea className="textarea" rows={3} placeholder="粘贴章节目录或正文" value={contentText} onChange={(e) => setContentText(e.target.value)} />
              <button type="button" className="btn btn-primary" onClick={handleCompile}>提交编译</button>
            </div>
          </FrameSection>

          <FrameSection title="已导入资料列表">
            {imports.length === 0 ? <Empty>暂未导入参考资料。</Empty> : (
              <div className="stack-sm">
                {imports.map((imp) => (
                  <div key={imp.id} className="card-inner row-between">
                    <div>
                      <strong>{imp.filename}</strong>
                      <div className="small muted">{imp.extract_mode} · 编译 {imp.compiled_nodes_count ?? 0} 节点</div>
                    </div>
                    <Pill tone={imp.status === "ready" ? "success" : "warning"}>{imp.status}</Pill>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="major" id="tree" active={tab === "tree"}>
        <FrameSection title="章节知识树与掌握状态">
          {nodes.length === 0 ? <Empty>暂无章节节点。</Empty> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>章节</th><th>考点</th><th>重要度</th><th>状态切换</th><th className="num">正确率</th></tr></thead>
                <tbody>
                  {nodes.map((n) => (
                    <tr key={n.node_id}>
                      <td className="small muted">{n.chapter_title}</td>
                      <td>{n.node_title}</td>
                      <td className="num">{"★".repeat(Math.max(1, n.weight_stars ?? 2))}</td>
                      <td>
                        <select className="select" value={n.state} onChange={(e) => updateNodeState(n.node_id, e.target.value)}>
                          <option value="unseen">未开始</option>
                          <option value="learning">学习中</option>
                          <option value="degraded">需巩固</option>
                          <option value="mastered">已掌握</option>
                        </select>
                      </td>
                      <td className="num">{Math.round((n.accuracy_rate ?? 0) * 100)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="major" id="past" active={tab === "past"}>
        <FrameSection title="无答案回忆版真题溯源推导">
          <div className="stack-sm">
            <textarea className="textarea" rows={3} placeholder="粘贴回忆版专业课真题" value={pastQ} onChange={(e) => setPastQ(e.target.value)} />
            <div>
              <button type="button" className="btn btn-primary btn-sm" onClick={runDerive}>生成参考答题框架</button>
            </div>
            {pastDerive ? (
              <div className="card-inner is-subtle small stack-sm">
                {(pastDerive.framework ?? []).map((line: string, idx: number) => <div key={idx}>{line}</div>)}
                {pastDerive.matched_references?.length > 0 ? (
                  <div className="muted">关联知识卡：{pastDerive.matched_references.map((r: any) => r.title).join("、")}</div>
                ) : null}
              </div>
            ) : null}
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="major" id="dual" active={tab === "dual"}>
        <div className="grid-2">
          <FrameSection title="高频名词解释闪卡">
            <div className="stack-sm">
              {(termsData?.items ?? []).map((t: any) => (
                <div key={t.term} className="card-inner small stack-sm">
                  <strong>{t.term}</strong>
                  <div>{t.definition}</div>
                  <div className="muted">类比记忆：{t.analogy}</div>
                </div>
              ))}
              {errors.map((err) => (
                <div key={err.error_id} className="card-inner stack-sm small">
                  <strong>错题：{err.stem_md}</strong>
                  <div className="muted">{err.breakpoint_diagnosis}</div>
                </div>
              ))}
            </div>
          </FrameSection>

          <FrameSection title="论述题 / 代码复杂度即时精批">
            <div className="stack-sm">
              <select className="select" value={subKind} onChange={(e) => setSubKind(e.target.value)}>
                <option value="major_essay">文科论述 / 名词解释</option>
                <option value="major_code">手写算法 / 代码审查</option>
              </select>
              <input className="input" value={subTitle} onChange={(e) => setSubTitle(e.target.value)} placeholder="题目名称" />
              <textarea className="textarea" rows={5} value={subInput} onChange={(e) => setSubInput(e.target.value)} placeholder="输入论述提纲或伪代码" />
              <button type="button" className="btn btn-primary" onClick={handleSubmitSub}>提交并即时精批</button>
              {subGrade ? (
                <div className="card-inner is-subtle small stack-sm">
                  <strong>预估得分：{subGrade.estimated_score}</strong>
                  <div>{subGrade.annotated_feedback_md}</div>
                </div>
              ) : null}
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="major" id="cross" active={tab === "cross"}>
        <div className="grid-2">
          <FrameSection title="专业术语大白话翻译器">
            <div className="stack-sm">
              <div className="row">
                <input className="input" placeholder="如：信号量、特征值、卷积" value={jargonInput} onChange={(e) => setJargonInput(e.target.value)} />
                <button type="button" className="btn btn-primary btn-sm" onClick={runJargon}>翻译</button>
              </div>
              {jargonRes ? (
                <div className="card-inner is-subtle small stack-sm">
                  <strong>{jargonRes.term}</strong>
                  <div>{jargonRes.analogy}</div>
                  <div className="muted">{jargonRes.formal_tip}</div>
                </div>
              ) : null}
            </div>
          </FrameSection>

          <FrameSection title="跨考先修补课单">
            <div className="stack-sm">
              {crossPlan.length === 0 ? (
                <Empty>当前为本专业备考；在个人资料开启「跨考」即可生成高权重先修清单。</Empty>
              ) : (
                crossPlan.map((item: any) => (
                  <div key={item.node_id} className="card-inner row-between small">
                    <span><strong>{item.node_title}</strong>（建议 {item.suggested_minutes} 分钟）</span>
                    <Pill tone={item.needs_makeup ? "warning" : "success"}>{item.needs_makeup ? "待补" : "已稳"}</Pill>
                  </div>
                ))
              )}
            </div>
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
