import { useEffect, useState } from "react";
import { CheckCircle2, FilePlus2, GitBranch, Search, ShieldAlert, XCircle } from "lucide-react";
import { api } from "../api";
import { useResource } from "../useResource";
import type {
  ContextPreview,
  KbEntryDetail,
  KbEntryListResponse,
  KbLivingGraph,
  KbOverview,
  KbValidationResult,
} from "../types";
import {
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Metric,
  Pill,
  StrikeDots,
  TabPanel,
  Tabs,
} from "../components/ui";

const KB_TABS = [
  { id: "browse", label: "四级知识库浏览" },
  { id: "ingest", label: "知识入库与文档编译" },
  { id: "graph", label: "动态生长图谱" },
  { id: "sandbox", label: "自进化验证与盲测沙盒" },
];

const CAT_LABELS: Record<string, string> = {
  rules: "铁律与策略",
  memory: "病灶与助记",
  syllabus: "考纲知识卡",
  exams: "真题与母题",
  templates: "变式与模板",
  references: "底本与考情源",
};

const PILLAR_LABELS: Record<string, string> = {
  insight: "道（直觉洞见）",
  method: "术（解题方法）",
  pitfall: "戒（错因雷区）",
};

export default function KnowledgeBaseView() {
  const [tab, setTab] = useState("browse");
  const { data: overview, reload: reloadOverview } = useResource<KbOverview>(
    () => api.get("/api/kb/overview"),
    [],
  );

  // 浏览过滤
  const [scope, setScope] = useState("all");
  const [category, setCategory] = useState("");
  const [domain, setDomain] = useState("");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<KbEntryDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const entriesUrl = `/api/kb/entries?scope=${encodeURIComponent(scope)}&category=${encodeURIComponent(
    category,
  )}&domain=${encodeURIComponent(domain)}&query=${encodeURIComponent(query)}`;
  const {
    data: listData,
    loading: listLoading,
    error: listError,
    reload: reloadList,
  } = useResource<KbEntryListResponse>(() => api.get(entriesUrl), [entriesUrl]);

  const {
    data: graphData,
    loading: graphLoading,
    reload: reloadGraph,
  } = useResource<KbLivingGraph>(() => api.get("/api/kb/living-graph"), []);

  const [pillarFilter, setPillarFilter] = useState("all");

  // 入库与编译表单
  const [newTitle, setNewTitle] = useState("");
  const [newType, setNewType] = useState("lesson");
  const [newDomain, setNewDomain] = useState("math2");
  const [newSummary, setNewSummary] = useState("");
  const [newFix, setNewFix] = useState("");

  const [docName, setDocName] = useState("");
  const [docDomain, setDocDomain] = useState("major_408");
  const [docMode, setDocMode] = useState("pdf_text");
  const [docContent, setDocContent] = useState("");

  // 盲区新建
  const [gapTitle, setGapTitle] = useState("");
  const [gapDomain, setGapDomain] = useState("math2");
  const [gapMissing, setGapMissing] = useState("");

  // 盲测沙盒
  const [sbRole, setSbRole] = useState("math_tutor");
  const [sbDomain, setSbDomain] = useState("math2");
  const [sbBlind, setSbBlind] = useState("mock_exam_strict");
  const [sbQuery, setSbQuery] = useState("二重积分极坐标怎么定限");
  const [preview, setPreview] = useState<ContextPreview | null>(null);

  const [notice, setNotice] = useState<{ tone: "success" | "danger"; text: string } | null>(null);

  const entries = listData?.entries ?? [];

  useEffect(() => {
    if (!selectedId && entries.length > 0) {
      setSelectedId(entries[0].entry_id);
    }
  }, [entries, selectedId]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let alive = true;
    setDetailLoading(true);
    api
      .get<KbEntryDetail>(`/api/kb/entries/${encodeURIComponent(selectedId)}`)
      .then((res) => {
        if (alive) setDetail(res);
      })
      .catch(() => {
        if (alive) setDetail(null);
      })
      .finally(() => {
        if (alive) setDetailLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedId]);

  const refreshAll = () => {
    reloadOverview();
    reloadList();
    reloadGraph();
  };

  const handleCreateEntry = async () => {
    if (!newTitle.trim() || !newSummary.trim()) {
      setNotice({ tone: "danger", text: "请填写标题和核心内容" });
      return;
    }
    try {
      const fields =
        newType === "lesson"
          ? {
              context: newSummary.trim(),
              risk: "未及时核验易造成同类失分",
              fix: newFix.trim() || newSummary.trim(),
            }
          : newType === "rule"
            ? {
                statement: newSummary.trim(),
                rationale: newFix.trim() || "个人备考沉淀",
                severity: "soft",
              }
            : newType === "procedure"
              ? {
                  goal: newTitle.trim(),
                  steps: [newSummary.trim(), newFix.trim()].filter(Boolean),
                }
              : newType === "definition"
                ? { term: newTitle.trim(), definition: newSummary.trim() }
                : newType === "correction"
                  ? { wrong: newSummary.trim(), right: newFix.trim() || "按考纲规范核验" }
                  : { content: newSummary.trim(), usage: newFix.trim() || "备考写作或答题" };

      const res = await api.post<any>("/api/kb/entries", {
        type_id: newType,
        title: newTitle.trim(),
        domain: newDomain,
        fields,
        sources: [{ source_type_id: "knowledge_entry", title: "手动录入", locator: "ui:kb-center" }],
      });
      setNewTitle("");
      setNewSummary("");
      setNewFix("");
      setSelectedId(res.entry_id ?? "");
      setNotice({ tone: "success", text: `已写入个人库（试用态），编号 ${res.entry_id ?? ""}` });
      refreshAll();
    } catch (e: any) {
      setNotice({ tone: "danger", text: e?.message || "写入失败" });
    }
  };

  const handleCompileDoc = async () => {
    if (!docName.trim() || !docContent.trim()) {
      setNotice({ tone: "danger", text: "请填写资料名称与章节文本" });
      return;
    }
    try {
      const res = await api.post<any>("/api/kb/compile-doc", {
        filename: docName.trim(),
        subject_domain: docDomain,
        extract_mode: docMode,
        content_text: docContent.trim(),
      });
      setDocName("");
      setDocContent("");
      setNotice({
        tone: "success",
        text: `已生成结构化知识卡（${res.compiled_nodes_count ?? 1} 个节点）`,
      });
      refreshAll();
    } catch (e: any) {
      setNotice({ tone: "danger", text: e?.message || "文档编译失败" });
    }
  };

  const handleCreateGap = async () => {
    if (!gapTitle.trim() || !gapMissing.trim()) {
      setNotice({ tone: "danger", text: "请填写盲区标题与缺失点" });
      return;
    }
    try {
      await api.post("/api/ukb/gaps", {
        domain: gapDomain,
        gap_kind: "precision_or_insight",
        title: gapTitle.trim(),
        goal: gapTitle.trim(),
        missing_mechanism: gapMissing.trim(),
      });
      setGapTitle("");
      setGapMissing("");
      setNotice({ tone: "success", text: "盲区已登记并参与自动合并" });
      refreshAll();
    } catch (e: any) {
      setNotice({ tone: "danger", text: e?.message || "新增盲区失败" });
    }
  };

  const handleResolveGap = async (gapId: string) => {
    try {
      await api.post(`/api/ukb/gaps/${encodeURIComponent(gapId)}/resolve`, {
        resolution_note: "已完成复习并验证掌握",
      });
      setNotice({ tone: "success", text: "盲区已标记销项" });
      refreshAll();
    } catch (e: any) {
      setNotice({ tone: "danger", text: e?.message || "销项失败" });
    }
  };

  const handleValidateTrial = async (entryId: string, outcome: "pass" | "fail") => {
    try {
      const roundRef = `ui-round-${Date.now()}`;
      const res = await api.post<KbValidationResult>(
        `/api/kb/trials/${encodeURIComponent(entryId)}/validate`,
        { round_ref: roundRef, outcome, note: outcome === "pass" ? "前端验证通过" : "前端判定失效" },
      );
      setNotice({
        tone: outcome === "pass" ? "success" : "danger",
        text: res.promoted
          ? "已满轮次验证，晋升为正式条目"
          : `状态更新：${res.status}（${res.verified_rounds}/${res.required_rounds}）`,
      });
      refreshAll();
    } catch (e: any) {
      setNotice({ tone: "danger", text: e?.message || "验证操作失败" });
    }
  };

  const handlePreviewContext = async () => {
    try {
      const res = await api.post<ContextPreview>("/api/kb/context-preview", {
        agent_role: sbRole,
        subject_domain: sbDomain,
        query: sbQuery,
        blind_preset: sbBlind,
      });
      setPreview(res);
    } catch (e: any) {
      setNotice({ tone: "danger", text: e?.message || "沙盒装配失败" });
    }
  };

  const trialEntries = entries.filter((e) => e.scope === "personal" && e.status === "trial");
  const filteredTopics = (graphData?.topic_states ?? []).filter(
    (t) => pillarFilter === "all" || t.pillar === pillarFilter,
  );

  return (
    <div className="view">
      <div className="view-head">
        <h2>知识库中心</h2>
        <button type="button" className="btn btn-sm" onClick={refreshAll}>
          刷新统计
        </button>
      </div>

      <div className="metrics-row">
        <Metric label="公共权威条目" value={overview?.public?.total ?? "--"} note="只读保护" />
        <Metric label="个人私有条目" value={overview?.personal?.total ?? "--"} note="可演化" />
        <Metric label="未销项盲区" value={overview?.gaps?.open ?? "--"} accent />
        <Metric label="已激活原理桥" value={overview?.bridges?.active ?? "--"} />
        <Metric label="待审入库单" value={overview?.intake?.pending ?? "--"} />
      </div>

      {notice ? (
        <div className={`notice ${notice.tone === "success" ? "success" : "error"}`} role="status">
          <span>{notice.text}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice(null)}>
            关闭
          </button>
        </div>
      ) : null}

      <Tabs idPrefix="kb" tabs={KB_TABS} value={tab} onChange={setTab} label="知识库管理" />

      <TabPanel idPrefix="kb" id="browse" active={tab === "browse"}>
        <div className="stack">
          <div className="kb-filter-bar">
            <select className="select" value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="all">全部库（公共 + 个人）</option>
              <option value="public">仅公共权威库</option>
              <option value="personal">仅个人私有库</option>
            </select>
            <select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">全部分类</option>
              {Object.entries(CAT_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <select className="select" value={domain} onChange={(e) => setDomain(e.target.value)}>
              <option value="">全部学科域</option>
              <option value="math1">数学一</option>
              <option value="math2">数学二</option>
              <option value="math3">数学三</option>
              <option value="eng1">英语一</option>
              <option value="eng2">英语二</option>
              <option value="politics">政治</option>
              <option value="major_408">专业课 408</option>
              <option value="macro_policy">择校与政策</option>
            </select>
            <div className="row" style={{ gap: 6 }}>
              <Search size={15} className="muted" />
              <input
                className="input"
                type="search"
                placeholder="检索标题或内容"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
          </div>

          {listError ? <ErrorNotice message={listError} onRetry={reloadList} /> : null}

          <div className="kb-split">
            <div className="card" style={{ padding: 10 }}>
              {listLoading ? (
                <Loading />
              ) : entries.length === 0 ? (
                <Empty>没有符合条件的知识条目。</Empty>
              ) : (
                <div className="stack-sm">
                  {entries.map((entry) => (
                    <button
                      key={entry.entry_id}
                      type="button"
                      className={`kb-entry-btn scope-${entry.scope}${selectedId === entry.entry_id ? " active" : ""}`}
                      onClick={() => setSelectedId(entry.entry_id)}
                    >
                      <div className="row-between small muted">
                        <Pill tone={entry.scope === "public" ? "primary" : "warning"}>
                          {entry.scope === "public" ? "公共" : "个人"}
                        </Pill>
                        <Pill tone={entry.status === "active" ? "success" : "warning"}>
                          {entry.status === "active" ? "正式" : entry.status === "trial" ? "试用" : entry.status}
                        </Pill>
                      </div>
                      <div className="kb-entry-title">{entry.title}</div>
                      <div className="small muted">{entry.summary}</div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <FrameSection title={detail?.title ?? "条目详情"}>
              {detailLoading ? (
                <Loading />
              ) : !detail ? (
                <Empty>请从左侧选择一条知识卡查看完整字段与溯源信息。</Empty>
              ) : (
                <div className="stack-sm">
                  <div className="chips">
                    <Pill tone={detail.scope === "public" ? "primary" : "warning"}>
                      {detail.scope === "public" ? "公共权威库" : "个人私有库"}
                    </Pill>
                    <span className="tag">{CAT_LABELS[detail.category] ?? detail.category}</span>
                    <span className="tag">{detail.type_id}</span>
                    <span className="tag num">修订 v{detail.rev_no ?? 1}</span>
                  </div>
                  <div className="card-inner stack-sm">
                    <strong>正文结构字段</strong>
                    {Object.entries(detail.fields ?? {}).map(([k, v]) => (
                      <div key={k} className="small">
                        <span className="muted">{k}：</span>
                        <span>{typeof v === "string" ? v : JSON.stringify(v)}</span>
                      </div>
                    ))}
                  </div>
                  <div className="card-inner stack-sm">
                    <strong>来源溯源</strong>
                    {(detail.sources ?? []).length === 0 ? (
                      <span className="small muted">暂无来源记录</span>
                    ) : (
                      (detail.sources ?? []).map((src, idx) => (
                        <div key={idx} className="small">
                          {src.title}（{src.locator}）
                        </div>
                      ))
                    )}
                  </div>
                  {(detail.conditions ?? []).length > 0 ? (
                    <div className="card-inner stack-sm">
                      <strong>适用条件</strong>
                      <div className="chips">
                        {detail.conditions.map((cond, idx) => (
                          <span key={idx} className="tag">
                            {cond.key_id ?? cond.key} {cond.op} {JSON.stringify(cond.value ?? cond.value_json)}
                          </span>
                        ))}
                      </div>
                    </div>
                  ) : null}
                  {(detail.relations ?? []).length > 0 ? (
                    <div className="card-inner stack-sm">
                      <strong>图谱关系</strong>
                      {detail.relations?.map((rel, idx) => (
                        <div key={idx} className="small muted">
                          {rel.rel_id} → {rel.dst_entry ?? rel.src_entry}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              )}
            </FrameSection>
          </div>
        </div>
      </TabPanel>

      <TabPanel idPrefix="kb" id="ingest" active={tab === "ingest"}>
        <div className="grid-2">
          <FrameSection title="新建个人知识卡（先入试用态）">
            <div className="stack-sm">
              <label className="field">
                <span>标题</span>
                <input
                  className="input"
                  placeholder="如：含参极限先判最低阶项"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                />
              </label>
              <div className="form-grid-2">
                <label className="field">
                  <span>条目类型</span>
                  <select className="select" value={newType} onChange={(e) => setNewType(e.target.value)}>
                    <option value="lesson">经验教训</option>
                    <option value="procedure">步骤方法</option>
                    <option value="rule">策略规则</option>
                    <option value="definition">概念定义</option>
                    <option value="correction">错题纠正</option>
                    <option value="template">可复用模板</option>
                  </select>
                </label>
                <label className="field">
                  <span>所属学科域</span>
                  <select className="select" value={newDomain} onChange={(e) => setNewDomain(e.target.value)}>
                    <option value="math2">数学二</option>
                    <option value="math1">数学一</option>
                    <option value="eng2">英语二</option>
                    <option value="eng1">英语一</option>
                    <option value="politics">政治</option>
                    <option value="major_408">专业课 408</option>
                  </select>
                </label>
              </div>
              <label className="field">
                <span>核心内容 / 触发情境</span>
                <textarea
                  className="textarea"
                  rows={3}
                  value={newSummary}
                  onChange={(e) => setNewSummary(e.target.value)}
                />
              </label>
              <label className="field">
                <span>对策 / 正确做法（选填）</span>
                <textarea
                  className="textarea"
                  rows={2}
                  value={newFix}
                  onChange={(e) => setNewFix(e.target.value)}
                />
              </label>
              <button type="button" className="btn btn-primary" onClick={handleCreateEntry}>
                <FilePlus2 size={14} />
                写入个人知识库
              </button>
            </div>
          </FrameSection>

          <FrameSection title="专业课教材 / 大纲 / 真题编译">
            <div className="stack-sm">
              <label className="field">
                <span>资料名称</span>
                <input
                  className="input"
                  placeholder="如：408 数据结构强化笔记"
                  value={docName}
                  onChange={(e) => setDocName(e.target.value)}
                />
              </label>
              <div className="form-grid-2">
                <label className="field">
                  <span>学科域</span>
                  <select className="select" value={docDomain} onChange={(e) => setDocDomain(e.target.value)}>
                    <option value="major_408">408 计算机</option>
                    <option value="major_312">312 心理学</option>
                    <option value="major_333">333 教育综合</option>
                    <option value="major_custom">自命题专业课</option>
                  </select>
                </label>
                <label className="field">
                  <span>提取方式</span>
                  <select className="select" value={docMode} onChange={(e) => setDocMode(e.target.value)}>
                    <option value="pdf_text">PDF 文本目录提取</option>
                    <option value="pdf_vision">PDF 转图多模态提取</option>
                    <option value="ocr_page">逐页 OCR 识别</option>
                    <option value="raw_text">粘贴讲义直接编译</option>
                  </select>
                </label>
              </div>
              <label className="field">
                <span>章节内容或目录文本</span>
                <textarea
                  className="textarea"
                  rows={5}
                  placeholder="按章节粘贴关键概念、公式或名词解释，系统编译为可定位知识卡"
                  value={docContent}
                  onChange={(e) => setDocContent(e.target.value)}
                />
              </label>
              <button type="button" className="btn btn-primary" onClick={handleCompileDoc}>
                编译入个人库
              </button>
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="kb" id="graph" active={tab === "graph"}>
        {graphLoading ? (
          <Loading />
        ) : (
          <div className="stack">
            <FrameSection
              title="主题主干（道 / 术 / 戒）"
              actions={
                <select
                  className="select"
                  style={{ width: 160 }}
                  value={pillarFilter}
                  onChange={(e) => setPillarFilter(e.target.value)}
                >
                  <option value="all">全部三柱</option>
                  <option value="insight">道（洞见）</option>
                  <option value="method">术（方法）</option>
                  <option value="pitfall">戒（雷区）</option>
                </select>
              }
            >
              {filteredTopics.length === 0 ? (
                <Empty>当前分类下暂无主题卡片。</Empty>
              ) : (
                <div className="pillar-grid">
                  {filteredTopics.map((item) => (
                    <div key={item.entry_id} className={`pillar-card pillar-${item.pillar}`}>
                      <div className="row-between small">
                        <Pill tone={item.pillar === "pitfall" ? "danger" : item.pillar === "method" ? "primary" : "success"}>
                          {PILLAR_LABELS[item.pillar] ?? item.pillar}
                        </Pill>
                        <span className="muted num">验证 {item.verified_tasks_count ?? 0}</span>
                      </div>
                      <strong>{item.title}</strong>
                      <span className="small muted">{item.domain}</span>
                    </div>
                  ))}
                </div>
              )}
            </FrameSection>

            <div className="grid-2">
              <FrameSection title="动态知识盲区">
                <div className="stack-sm">
                  <div className="form-grid-2">
                    <input
                      className="input"
                      placeholder="新盲区标题"
                      value={gapTitle}
                      onChange={(e) => setGapTitle(e.target.value)}
                    />
                    <select className="select" value={gapDomain} onChange={(e) => setGapDomain(e.target.value)}>
                      <option value="math2">数学二</option>
                      <option value="eng2">英语二</option>
                      <option value="politics">政治</option>
                      <option value="major_408">专业课 408</option>
                    </select>
                  </div>
                  <div className="row">
                    <input
                      className="input"
                      placeholder="缺失的方法或理解断点"
                      value={gapMissing}
                      onChange={(e) => setGapMissing(e.target.value)}
                    />
                    <button type="button" className="btn btn-sm" onClick={handleCreateGap}>
                      登记
                    </button>
                  </div>
                  {(graphData?.gaps?.open ?? []).map((g) => (
                    <div key={g.gap_id} className="card-inner row-between">
                      <div>
                        <strong>{g.title}</strong>
                        <div className="small muted">
                          {g.domain} · 复现 {g.hit_count} 次
                        </div>
                      </div>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => handleResolveGap(g.gap_id)}
                      >
                        标记销项
                      </button>
                    </div>
                  ))}
                </div>
              </FrameSection>

              <FrameSection
                title={
                  <span className="row">
                    <GitBranch size={15} />
                    跨域原理桥
                  </span>
                }
              >
                <div className="stack-sm">
                  {(graphData?.bridges ?? []).length === 0 ? (
                    <Empty>暂无原理桥记录。</Empty>
                  ) : (
                    (graphData?.bridges ?? []).map((b) => (
                      <div key={b.bridge_id} className="card-inner stack-sm">
                        <div className="row-between">
                          <strong>{b.title}</strong>
                          <Pill tone={b.status === "active" ? "success" : "warning"}>
                            {b.status === "active" ? "已激活" : "候选中"}
                          </Pill>
                        </div>
                        <div className="small muted">{b.abstract_principle}</div>
                        <div className="chips">
                          {(b.domains ?? []).map((d) => (
                            <span key={d} className="tag">
                              {d}
                            </span>
                          ))}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </FrameSection>
            </div>
          </div>
        )}
      </TabPanel>

      <TabPanel idPrefix="kb" id="sandbox" active={tab === "sandbox"}>
        <div className="grid-2">
          <FrameSection title="试用经验验证队列（满 3 轮转正式）">
            {trialEntries.length === 0 ? (
              <Empty>当前没有待验证的试用条目，可在「知识入库」中新增。</Empty>
            ) : (
              <div className="stack-sm">
                {trialEntries.map((item) => (
                  <div key={item.entry_id} className="card-inner stack-sm">
                    <div className="row-between">
                      <strong>{item.title}</strong>
                      <StrikeDots passed={Number((item as any).verified_rounds ?? 0)} total={3} label="验证" />
                    </div>
                    <div className="small muted">{item.summary}</div>
                    <div className="actions-row">
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => handleValidateTrial(item.entry_id, "pass")}
                      >
                        <CheckCircle2 size={13} />
                        记 1 轮有效
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => handleValidateTrial(item.entry_id, "fail")}
                      >
                        <XCircle size={13} />
                        判定失效
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>

          <FrameSection
            title={
              <span className="row">
                <ShieldAlert size={15} />
                四槽位上下文与盲测沙盒
              </span>
            }
          >
            <div className="stack-sm">
              <div className="form-grid-3">
                <select className="select" value={sbRole} onChange={(e) => setSbRole(e.target.value)}>
                  <option value="math_tutor">数学导师</option>
                  <option value="feynman_coach">费曼追问</option>
                  <option value="english_coach">英语教练</option>
                  <option value="politics_tutor">政治排雷</option>
                  <option value="major_tutor">专业课助教</option>
                </select>
                <select className="select" value={sbDomain} onChange={(e) => setSbDomain(e.target.value)}>
                  <option value="math2">数学二</option>
                  <option value="eng2">英语二</option>
                  <option value="politics">政治</option>
                  <option value="major_408">专业课 408</option>
                </select>
                <select className="select" value={sbBlind} onChange={(e) => setSbBlind(e.target.value)}>
                  <option value="normal_study">日常答疑</option>
                  <option value="socratic_hint">启发防剧透</option>
                  <option value="feynman_challenger">费曼盲测</option>
                  <option value="mock_exam_strict">严格模考</option>
                </select>
              </div>
              <div className="row">
                <input
                  className="input"
                  value={sbQuery}
                  onChange={(e) => setSbQuery(e.target.value)}
                  placeholder="输入测试提问"
                />
                <button type="button" className="btn btn-primary btn-sm" onClick={handlePreviewContext}>
                  运行装配
                </button>
              </div>
              {preview ? (
                <div className="stack-sm">
                  <div className="chips">
                    <Pill tone={preview.excluded_categories.length > 0 ? "warning" : "success"}>
                      已屏蔽：{preview.excluded_categories.join("、") || "无"}
                    </Pill>
                    <span className="tag num">长度 {preview.total_chars} 字符</span>
                  </div>
                  <div className="slot-grid">
                    <div className="card-inner small">
                      <strong>槽位 1 · 硬约束与溯源</strong>
                      <div className="muted">
                        考季 {preview.slot1_hard_constraints?.exam_cycle ?? "--"} · 目标数{" "}
                        {(preview.slot1_hard_constraints?.target_schools ?? []).length}
                      </div>
                    </div>
                    <div className="card-inner small">
                      <strong>槽位 2 · 目标知识卡</strong>
                      <div className="muted">
                        命中卡片 {(preview.slot2_target_knowledge?.topic_cards ?? []).length} 张
                      </div>
                    </div>
                    <div className="card-inner small">
                      <strong>槽位 3 · 个人认知</strong>
                      <div className="muted">
                        盲区 {(preview.slot3_student_twin?.open_gap_titles ?? preview.slot3_student_twin?.open_gaps ?? []).length} 条
                      </div>
                    </div>
                    <div className="card-inner small">
                      <strong>槽位 4 · 可下钻目录</strong>
                      <div className="muted">
                        目录 {(preview.slot4_drilldown_index?.candidate_entries ?? preview.slot4_drilldown_index?.entries ?? []).length} 项
                      </div>
                    </div>
                  </div>
                </div>
              ) : (
                <Empty>点击「运行装配」检查不同盲测预设下的上下文屏蔽效果。</Empty>
              )}
            </div>
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
