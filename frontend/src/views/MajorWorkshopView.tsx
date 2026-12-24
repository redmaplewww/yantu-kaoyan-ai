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
  const [majorMode, setMajorMode] = useState("unified");
  const [filename, setFilename] = useState("");
  const [extractMode, setExtractMode] = useState("pdf_text");
  const [contentText, setContentText] = useState("");

  const [subKind, setSubKind] = useState("major_essay");
  const [subTitle, setSubTitle] = useState("论述题或算法题演练");
  const [subInput, setSubInput] = useState("");
  const [notice, setNotice] = useState("");

  const handleCompile = async () => {
    if (!filename.trim() || !contentText.trim()) {
      setNotice("请填写资料名称与章节文本");
      return;
    }
    try {
      await api.post("/api/kb/compile-doc", {
        filename: filename.trim(),
        subject_domain: "major_408",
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

  const handleSubmitSub = async () => {
    if (!subInput.trim()) {
      setNotice("请先输入作答内容");
      return;
    }
    try {
      await api.post("/api/subjective/submit", {
        subject: subKind,
        prompt_title: subTitle.trim() || "专业课作答",
        user_input: subInput.trim(),
      });
      setSubInput("");
      setNotice("作答已存档，后续可接入真实批改工作流");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载专业课工坊…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无专业课工坊数据。</Empty>;

  const nodes: any[] = data.nodes ?? [];
  const imports: any[] = data.imports ?? data.doc_imports ?? [];
  const errors: any[] = data.errors ?? [];
  const submissions: any[] = data.submissions ?? [];
  const crossGuide: any[] = data.cross_exam_guide ?? [];
  const pastStats: any[] = data.past_exam_stats ?? data.freq_stats ?? [];

  return (
    <div className="view">
      <div className="view-head">
        <h2>专业课工坊</h2>
        <TutorActionButton
          role="major_tutor"
          domain="major_408"
          prompt="请根据我的专业课范围帮我梳理本周最值得优先攻克的章节与高频考点。"
          label="请教专业课助教"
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

      <Tabs idPrefix="major" tabs={MAJOR_TABS} value={tab} onChange={setTab} label="专业课工坊模块" />

      <TabPanel idPrefix="major" id="mode" active={tab === "mode"}>
        <div className="grid-2">
          <FrameSection title="上传参考书 / 讲义 / 大纲编译">
            <div className="stack-sm">
              <div className="form-grid-2">
                <label className="field">
                  <span>专业课模式</span>
                  <select className="select" value={majorMode} onChange={(e) => setMajorMode(e.target.value)}>
                    <option value="unified">全国统考（408/312/333等）</option>
                    <option value="custom_stem">自命题理工计算</option>
                    <option value="custom_humanities">自命题文科论述</option>
                  </select>
                </label>
                <label className="field">
                  <span>提取方式</span>
                  <select className="select" value={extractMode} onChange={(e) => setExtractMode(e.target.value)}>
                    <option value="pdf_text">PDF 文本目录提取</option>
                    <option value="pdf_vision">PDF 转图多模态提取</option>
                    <option value="ocr_page">逐页 OCR 识别</option>
                    <option value="raw_text">粘贴讲义文本</option>
                  </select>
                </label>
              </div>
              <label className="field">
                <span>资料名称</span>
                <input
                  className="input"
                  placeholder="如：数据结构王道强化讲义"
                  value={filename}
                  onChange={(e) => setFilename(e.target.value)}
                />
              </label>
              <label className="field">
                <span>章节正文或目录</span>
                <textarea
                  className="textarea"
                  rows={4}
                  value={contentText}
                  onChange={(e) => setContentText(e.target.value)}
                />
              </label>
              <button type="button" className="btn btn-primary" onClick={handleCompile}>
                提交编译
              </button>
            </div>
          </FrameSection>

          <FrameSection title="已导入资料列表">
            {imports.length === 0 ? (
              <Empty>暂未导入参考资料。</Empty>
            ) : (
              <div className="stack-sm">
                {imports.map((imp) => (
                  <div key={imp.id} className="card-inner row-between">
                    <div>
                      <strong>{imp.filename}</strong>
                      <div className="small muted">
                        {imp.extract_mode} · 编译 {imp.compiled_nodes_count ?? 0} 节点
                      </div>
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
          {nodes.length === 0 ? (
            <Empty>暂无章节节点。</Empty>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>章节</th>
                    <th>考点</th>
                    <th>重要度</th>
                    <th>状态</th>
                    <th>正确率</th>
                  </tr>
                </thead>
                <tbody>
                  {nodes.map((n) => (
                    <tr key={n.node_id}>
                      <td className="small muted">{n.chapter_title}</td>
                      <td>{n.node_title}</td>
                      <td className="num">{"★".repeat(Math.max(1, n.weight_stars ?? 2))}</td>
                      <td><Pill>{n.state}</Pill></td>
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
        <FrameSection title="目标校历年真题考频与页码溯源">
          {pastStats.length === 0 ? (
            <div className="kv-grid">
              <div className="card-inner">
                <strong>回忆版真题溯源解析</strong>
                <div className="small muted">上传无答案真题后，依托指定参考书生成带章节页码的参考答案框架。</div>
              </div>
              <div className="card-inner">
                <strong>重复命题率统计</strong>
                <div className="small muted">按近 5-10 年题型分布与分值比重标记核心复习章节。</div>
              </div>
            </div>
          ) : (
            <div className="stack-sm">
              {pastStats.map((p, idx) => (
                <div key={idx} className="card-inner row-between">
                  <strong>{p.chapter ?? p.title}</strong>
                  <span className="small muted num">{p.frequency ?? p.count} 次</span>
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="major" id="dual" active={tab === "dual"}>
        <div className="grid-2">
          <FrameSection title="专业错题本（理工计算 / 文科简答）">
            {errors.length === 0 ? (
              <Empty>暂无专业课错题记录。</Empty>
            ) : (
              <div className="stack-sm">
                {errors.map((err) => (
                  <div key={err.error_id} className="card-inner stack-sm">
                    <strong>{err.stem_md}</strong>
                    <div className="small muted">{err.breakpoint_diagnosis}</div>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>

          <FrameSection title="论述题 / 代码复杂度作答提交">
            <div className="stack-sm">
              <select className="select" value={subKind} onChange={(e) => setSubKind(e.target.value)}>
                <option value="major_essay">文科论述 / 名词解释</option>
                <option value="major_code">手写算法 / 代码审查</option>
              </select>
              <input
                className="input"
                value={subTitle}
                onChange={(e) => setSubTitle(e.target.value)}
                placeholder="题目名称"
              />
              <textarea
                className="textarea"
                rows={4}
                value={subInput}
                onChange={(e) => setSubInput(e.target.value)}
                placeholder="输入论述提纲或伪代码"
              />
              <button type="button" className="btn btn-primary" onClick={handleSubmitSub}>
                提交存档
              </button>
              <div className="small muted">历史存档：{submissions.length} 份</div>
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="major" id="cross" active={tab === "cross"}>
        <FrameSection
          title="跨考生零基础前置护航"
          actions={
            <TutorActionButton
              role="major_tutor"
              domain="major_408"
              prompt="我是跨考生，请用通俗类比帮我解释当前专业课最核心的 3 个先修术语。"
              label="术语通俗翻译"
            />
          }
        >
          <div className="kv-grid">
            {(crossGuide.length
              ? crossGuide
              : [
                  { title: "前置先修补课单", detail: "按目标专业补齐 2-4 周关键先修基础（如 C 语言、离散数学或信号基础）。" },
                  { title: "防挫败节奏梯度", detail: "首月阶段考核以基础概念理解为主，避免初期难度过陡劝退。" },
                ]
            ).map((item: any, idx: number) => (
              <div key={idx} className="card-inner">
                <strong>{item.title ?? item.label}</strong>
                <div className="small muted">{item.detail ?? item.description ?? ""}</div>
              </div>
            ))}
          </div>
        </FrameSection>
      </TabPanel>
    </div>
  );
}
