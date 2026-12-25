import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import Politics517Bank from "../components/Politics517Bank";
import type { Politics517JumpTarget } from "../components/Politics517Bank";
import PoliticsErrorAnalytics from "../components/PoliticsErrorAnalytics";
import {
  Disclosure,
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Metric,
  Pill,
  SegmentedControl,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const POL_TABS = [
  { id: "mcq", label: "选择题刷题与多选排雷" },
  { id: "analytics", label: "错题统计与诊断" },
  { id: "graph", label: "五科图谱与专题对比" },
  { id: "habits", label: "政治习惯微任务" },
  { id: "current", label: "年度时政热点映射" },
  { id: "essay", label: "分析题抽背与模拟卷" },
];

const MCQ_MODES = [
  { id: "bank517", label: "帽子题 500 题库" },
  { id: "trap_ab", label: "A/B 排雷精选" },
];

export default function PoliticsWorkshopView() {
  const [tab, setTab] = useState("mcq");
  const [mcqMode, setMcqMode] = useState("bank517");
  const [analyticsRev, setAnalyticsRev] = useState(0);
  const [jumpTarget, setJumpTarget] = useState<Politics517JumpTarget | null>(null);
  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/politics/workspace"),
    [],
  );
  const { data: mcqData } = useResource<Record<string, any>>(() => api.get("/api/politics/mcq"), []);

  const [picked, setPicked] = useState<Record<string, string[]>>({});
  const [mcqResults, setMcqResults] = useState<Record<string, any>>({});

  const [reciteStage, setReciteStage] = useState("L1");
  const [reciteTitle, setReciteTitle] = useState("结合材料分析新质生产力与高质量发展");
  const [reciteText, setReciteText] = useState("");
  const [reciteEval, setReciteEval] = useState<any>(null);
  const [mockPaper, setMockPaper] = useState<any>(null);
  const [notice, setNotice] = useState<string>("");

  const toggleHabit = async (habitId: string) => {
    try {
      await api.post("/api/habits/toggle", { habit_id: habitId });
      reload();
    } catch (e: any) {
      setNotice(e?.message || "更新失败");
    }
  };

  const toggleOption = (qid: string, key: string, kind: string) => {
    setPicked((prev) => {
      const cur = prev[qid] ?? [];
      if (kind === "single") return { ...prev, [qid]: [key] };
      return { ...prev, [qid]: cur.includes(key) ? cur.filter((x) => x !== key) : [...cur, key] };
    });
  };

  const submitMcq = async (qid: string) => {
    try {
      const res = await api.post<any>("/api/politics/mcq/submit", { id: qid, picked: picked[qid] ?? [] });
      setMcqResults((prev) => ({ ...prev, [qid]: res }));
      setNotice(res.correct ? "回答正确！" : "已自动沉淀至政治错题本并标记 A/B 轨道陷阱");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "判题失败");
    }
  };

  const evalRecite = async () => {
    if (!reciteText.trim()) {
      setNotice("请先输入你的作答要点");
      return;
    }
    try {
      const [ev] = await Promise.all([
        api.post<any>("/api/politics/recite-eval", { stage: reciteStage, topic: reciteTitle, text: reciteText.trim() }),
        api.post("/api/subjective/submit", {
          subject: "pol_essay",
          prompt_title: reciteTitle.trim() || "政治分析题练习",
          user_input: reciteText.trim(),
          auto_grade: true,
        }),
      ]);
      setReciteEval(ev);
      setNotice(`已评测：关键词覆盖率 ${ev.coverage_score}%`);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  const loadMockPaper = async (kind: string) => {
    try {
      const res = await api.get<any>(`/api/politics/mock-paper?kind=${encodeURIComponent(kind)}`);
      setMockPaper(res);
    } catch (e: any) {
      setNotice(e?.message || "组卷失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载政治工坊…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无政治工坊数据。</Empty>;

  const subjects: any[] = data.five_subjects ?? [];
  const timeline: any[] = data.timeline ?? [];
  const redBlack: any[] = data.red_black_cards ?? [];
  const habits: any[] = data.micro_habits ?? data.habits ?? [];
  const errors: any[] = data.errors ?? [];
  const trackCounts = data.track_counts ?? {};
  const affairs: any[] = data.current_affairs ?? [];
  const mcqs: any[] = mcqData?.items ?? [];

  return (
    <div className="view">
      <div className="view-head">
        <h2>政治工坊</h2>
        <TutorActionButton
          role="politics_guard"
          domain="politics"
          prompt="请出一道考研政治易混多选题，并按 A 类表述错与 B 类无关项逐项排雷。"
          label="请教政治排雷"
          variant="primary"
        />
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
        </div>
      ) : null}

      <Tabs idPrefix="pol" tabs={POL_TABS} value={tab} onChange={setTab} label="政治工坊模块" />

      <TabPanel idPrefix="pol" id="graph" active={tab === "graph"}>
        <div className="stack">
          <div className="grid-3">
            {subjects.map((sub) => (
              <div key={sub.subject_id} className="card stack-sm">
                <div className="row-between">
                  <strong>{sub.label}</strong>
                  <span className="small muted num">{sub.node_count} 考点</span>
                </div>
                <div className="small muted num">
                  掌握 {sub.mastered_count} / 学习中 {sub.learning_count} / 需巩固 {sub.degraded_count}
                </div>
              </div>
            ))}
          </div>
          <div className="grid-2">
            <FrameSection title="史纲关键节点时间轴">
              {timeline.length === 0 ? <Empty>暂无时间轴节点。</Empty> : (
                <div className="timeline">
                  {timeline.map((item, idx) => (
                    <div key={item.node_id} className={`timeline-item${idx === 0 ? " vermilion" : " past"}`}>
                      <div className="row-between">
                        <strong>{item.node_title}</strong>
                        <Pill tone={item.state === "mastered" ? "success" : "primary"}>{item.state}</Pill>
                      </div>
                      <div className="small muted" style={{ marginTop: 3 }}>{item.chapter_title}</div>
                    </div>
                  ))}
                </div>
              )}
            </FrameSection>
            <FrameSection title="高频易混帽子题红黑卡">
              {redBlack.length === 0 ? <Empty>暂无帽子题对比卡。</Empty> : (
                <div className="stack-sm">
                  {redBlack.map((card) => (
                    <div key={card.node_id} className="card-inner row-between">
                      <div>
                        <strong>{card.title}</strong>
                        <div className="small muted">{card.chapter_title}</div>
                      </div>
                      <span className="small num muted">{card.weight_stars ?? 2}★</span>
                    </div>
                  ))}
                </div>
              )}
            </FrameSection>
          </div>
        </div>
      </TabPanel>

      <TabPanel idPrefix="pol" id="habits" active={tab === "habits"}>
        <FrameSection title="今日碎片微习惯">
          <div className="stack-sm">
            {habits.length === 0 ? <Empty>暂未配置政治微习惯，可在「今日书桌」中新增。</Empty> : habits.map((h) => (
              <label key={h.id} className="card-inner row-between" style={{ cursor: "pointer" }}>
                <span className="row">
                  <input type="checkbox" checked={Boolean(h.completed)} onChange={() => toggleHabit(h.id)} />
                  <span>{h.title}</span>
                </span>
                <Pill tone={h.completed ? "success" : "warning"}>{h.completed ? "已完成" : "待打卡"}</Pill>
              </label>
            ))}
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="pol" id="mcq" active={tab === "mcq"}>
        <div className="stack">
          <div className="row-between">
            <SegmentedControl
              options={MCQ_MODES}
              value={mcqMode}
              onChange={setMcqMode}
              label="政治刷题模式切换"
            />
          </div>

          {mcqMode === "bank517" ? (
            <Politics517Bank
              jumpTarget={jumpTarget}
              onOpenAnalytics={() => setTab("analytics")}
              onMutate={() => {
                reload();
                setAnalyticsRev((n) => n + 1);
              }}
            />
          ) : (
            <div className="stack">
              <div className="metrics-row">
                <Metric label="政治错题总数" value={errors.length} />
                <Metric label="A 类表述本身有误" value={trackCounts.A ?? 0} />
                <Metric label="B 类表述对但无关" value={trackCounts.B ?? 0} />
              </div>

              <FrameSection title="在线刷题与 A/B 双轨排雷">
                <div className="stack-sm">
                  {mcqs.map((q) => {
                    const res = mcqResults[q.id];
                    const cur = picked[q.id] ?? [];
                    return (
                      <div key={q.id} className="card-inner stack-sm">
                        <div className="row-between">
                          <Pill tone={q.kind === "multi" ? "danger" : "primary"}>{q.kind === "multi" ? "多选" : "单选"}</Pill>
                          <span className="small muted">{q.subject}</span>
                        </div>
                        <strong className="small">{q.stem}</strong>
                        <div className="stack-sm">
                          {q.options.map((o: any) => (
                            <button
                              key={o.key}
                              type="button"
                              className={`btn btn-sm${cur.includes(o.key) ? " btn-primary" : ""}`}
                              style={{ justifyContent: "flex-start" }}
                              onClick={() => toggleOption(q.id, o.key, q.kind)}
                            >
                              {o.key}. {o.text}
                            </button>
                          ))}
                        </div>
                        <div>
                          <button type="button" className="btn btn-primary btn-sm" onClick={() => submitMcq(q.id)}>提交判题</button>
                        </div>
                        {res ? (
                          <div className="card-inner is-subtle small stack-sm">
                            <strong>{res.correct ? "答对" : `答错（正确：${res.answer.join("")}）`}</strong>
                            {(res.options_detail ?? []).map((od: any) => (
                              <div key={od.key}>{od.key}: {od.track ? `[${od.track}类陷阱] ` : ""}{od.note}</div>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              </FrameSection>

              {errors.length > 0 ? (
                <FrameSection title="政治错题归档">
                  <div className="stack-sm">
                    {errors.slice(0, 8).map((err) => (
                      <article key={err.error_id} className="error-card">
                        <strong className="small">{err.stem_md}</strong>
                        <Disclosure summary="查看排雷解析">
                          <div className="small">{err.correct_solution_md}</div>
                        </Disclosure>
                      </article>
                    ))}
                  </div>
                </FrameSection>
              ) : null}
            </div>
          )}
        </div>
      </TabPanel>

      <TabPanel idPrefix="pol" id="analytics" active={tab === "analytics"}>
        <PoliticsErrorAnalytics
          refreshKey={analyticsRev}
          onDrillChapter={(chapterNo) => {
            setJumpTarget({ chapter: chapterNo, status: "all", nonce: Date.now() });
            setMcqMode("bank517");
            setTab("mcq");
          }}
          onDrillQuestion={(questionId, wrongOnly) => {
            setJumpTarget({
              chapter: "all",
              questionId,
              status: wrongOnly ? "wrong" : "all",
              nonce: Date.now(),
            });
            setMcqMode("bank517");
            setTab("mcq");
          }}
        />
      </TabPanel>

      <TabPanel idPrefix="pol" id="current" active={tab === "current"}>
        <FrameSection title="年度时政热点与学科考点映射">
          {affairs.length === 0 ? <Empty>暂无时政映射节点。</Empty> : (
            <div className="kv-grid">
              {affairs.map((item, idx) => (
                <div key={idx} className="card-inner stack-sm">
                  <div className="row-between">
                    <strong>{item.phase_name ?? item.title ?? "时政专题"}</strong>
                    <Pill tone="primary">{item.event_date || "2027 考季"}</Pill>
                  </div>
                  <div className="small muted">{item.source_ref || ""}</div>
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="pol" id="essay" active={tab === "essay"}>
        <div className="grid-2">
          <FrameSection title="分析题三阶抽背评测">
            <div className="stack-sm">
              <select className="select" value={reciteStage} onChange={(e) => setReciteStage(e.target.value)}>
                <option value="L1">一阶 · 关键词挖空自测</option>
                <option value="L2">二阶 · 逻辑骨架复述</option>
                <option value="L3">三阶 · 限时盲背默写</option>
              </select>
              <input className="input" value={reciteTitle} onChange={(e) => setReciteTitle(e.target.value)} />
              <textarea className="textarea" rows={4} placeholder="写出核心原理与结合材料表述" value={reciteText} onChange={(e) => setReciteText(e.target.value)} />
              <button type="button" className="btn btn-primary" onClick={evalRecite}>提交并评测关键词</button>
              {reciteEval ? (
                <div className="card-inner is-subtle small stack-sm">
                  <strong>{reciteEval.level} · 关键词覆盖 {reciteEval.coverage_score}%</strong>
                  <div>命中：{(reciteEval.hit_keywords ?? []).join("、") || "无"}</div>
                  <div className="muted">待补：{(reciteEval.missed_keywords ?? []).join("、") || "已全覆盖"}</div>
                </div>
              ) : null}
            </div>
          </FrameSection>

          <FrameSection title="政治模拟卷生成器">
            <div className="stack-sm">
              <div className="actions-row">
                <button type="button" className="btn btn-primary btn-sm" onClick={() => loadMockPaper("mcq_40m")}>生成 40 分钟选择卷</button>
                <button type="button" className="btn btn-sm" onClick={() => loadMockPaper("full_180m")}>生成 3 小时整卷</button>
              </div>
              {mockPaper ? (
                <div className="card-inner is-subtle small stack-sm">
                  <strong>{mockPaper.title}（{mockPaper.duration_minutes} 分钟）</strong>
                  <div>选择题 {mockPaper.mcq?.length ?? 0} 题 · 分析题 {mockPaper.essay?.length ?? 0} 题</div>
                  {(mockPaper.essay ?? []).map((e: string, i: number) => <div key={i}>• {e}</div>)}
                </div>
              ) : (
                <Empty>选择卷型一键生成模拟测试清单。</Empty>
              )}
            </div>
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
