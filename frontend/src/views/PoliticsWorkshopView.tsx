import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import {
  Disclosure,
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

const POL_TABS = [
  { id: "graph", label: "五科图谱与专题对比" },
  { id: "habits", label: "政治习惯微任务" },
  { id: "mcq", label: "选择题刷题与多选排雷" },
  { id: "current", label: "年度时政热点映射" },
  { id: "essay", label: "分析题抽背与模拟卷" },
];

export default function PoliticsWorkshopView() {
  const [tab, setTab] = useState("graph");
  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get("/api/politics/workspace"),
    [],
  );
  const [reciteTitle, setReciteTitle] = useState("结合材料分析新质生产力与高质量发展");
  const [reciteText, setReciteText] = useState("");
  const [notice, setNotice] = useState<string>("");

  const toggleHabit = async (habitId: string) => {
    try {
      await api.post("/api/habits/toggle", { habit_id: habitId });
      reload();
    } catch (e: any) {
      setNotice(e?.message || "更新失败");
    }
  };

  const submitEssay = async () => {
    if (!reciteText.trim()) {
      setNotice("请先输入你的作答要点");
      return;
    }
    try {
      await api.post("/api/subjective/submit", {
        subject: "pol_essay",
        prompt_title: reciteTitle.trim() || "政治分析题练习",
        user_input: reciteText.trim(),
      });
      setReciteText("");
      setNotice("已提交并存档至主观题练习记录");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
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
  const reciteStages: any[] = data.recite_stages ?? [];
  const submissions: any[] = data.submissions ?? [];

  return (
    <div className="view">
      <div className="view-head">
        <h2>政治工坊</h2>
        <TutorActionButton
          role="politics_tutor"
          domain="politics"
          prompt="请出一道考研政治易混多选题，并按 A 类表述错与 B 类无关项逐项排雷。"
          label="请教政治排雷"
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
              {timeline.length === 0 ? (
                <Empty>暂无时间轴节点。</Empty>
              ) : (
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
              {redBlack.length === 0 ? (
                <Empty>暂无帽子题对比卡。</Empty>
              ) : (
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
            {habits.length === 0 ? (
              <Empty>暂未配置政治微习惯，可在「今日书桌」中新增。</Empty>
            ) : (
              habits.map((h) => (
                <label key={h.id} className="card-inner row-between" style={{ cursor: "pointer" }}>
                  <span className="row">
                    <input
                      type="checkbox"
                      checked={Boolean(h.completed)}
                      onChange={() => toggleHabit(h.id)}
                    />
                    <span>{h.title}</span>
                  </span>
                  <Pill tone={h.completed ? "success" : "warning"}>
                    {h.completed ? "已完成" : "待打卡"}
                  </Pill>
                </label>
              ))
            )}
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="pol" id="mcq" active={tab === "mcq"}>
        <div className="stack">
          <div className="metrics-row">
            <Metric label="多选错题总数" value={errors.length} />
            <Metric label="A 类表述本身有误" value={trackCounts.A ?? 0} />
            <Metric label="B 类表述对但无关" value={trackCounts.B ?? 0} />
          </div>
          {errors.length === 0 ? (
            <Empty>暂无政治多选错题记录。</Empty>
          ) : (
            <div className="stack-sm">
              {errors.map((err) => (
                <article key={err.error_id} className="error-card">
                  <div className="row-between">
                    <strong>{err.stem_md}</strong>
                    <Pill tone={err.status === "graduated" ? "success" : "warning"}>
                      {err.status === "graduated" ? "已掌握" : "待排雷"}
                    </Pill>
                  </div>
                  {err.breakpoint_diagnosis ? (
                    <div className="small muted">失误定位：{err.breakpoint_diagnosis}</div>
                  ) : null}
                  <Disclosure summary="查看双轨排雷解析">
                    <div className="small">{err.correct_solution_md}</div>
                  </Disclosure>
                </article>
              ))}
            </div>
          )}
        </div>
      </TabPanel>

      <TabPanel idPrefix="pol" id="current" active={tab === "current"}>
        <FrameSection title="年度时政热点与学科考点映射">
          {affairs.length === 0 ? (
            <Empty>框架已就绪，后续接入当季权威时政事件与章节映射。</Empty>
          ) : (
            <div className="kv-grid">
              {affairs.map((item, idx) => (
                <div key={idx} className="card-inner stack-sm">
                  <div className="row-between">
                    <strong>{item.title ?? item.topic ?? "时政专题"}</strong>
                    {item.source_ref ? <Pill tone="primary">官方来源</Pill> : null}
                  </div>
                  <div className="small muted">{item.summary ?? item.mapping ?? ""}</div>
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="pol" id="essay" active={tab === "essay"}>
        <div className="grid-2">
          <FrameSection title="分析题三阶抽背（挖空 / 骨架 / 盲背）">
            <div className="stack-sm">
              {(reciteStages.length ? reciteStages : [{ id: "L1", title: "关键词挖空背诵" }, { id: "L2", title: "逻辑骨架复述" }, { id: "L3", title: "语音或文字盲背" }]).map((s: any, idx: number) => (
                <div key={s.id ?? idx} className="card-inner">
                  <strong>{s.title ?? s.label ?? `阶梯 ${idx + 1}`}</strong>
                  <div className="small muted">{s.description ?? s.hint ?? "按核心采分关键词评测理解完整度"}</div>
                </div>
              ))}
            </div>
          </FrameSection>

          <FrameSection title="提交分析题演练">
            <div className="stack-sm">
              <label className="field">
                <span>题目主题</span>
                <input
                  className="input"
                  value={reciteTitle}
                  onChange={(e) => setReciteTitle(e.target.value)}
                />
              </label>
              <label className="field">
                <span>我的答案要点</span>
                <textarea
                  className="textarea"
                  rows={4}
                  placeholder="分点写出核心原理与结合材料表述"
                  value={reciteText}
                  onChange={(e) => setReciteText(e.target.value)}
                />
              </label>
              <button type="button" className="btn btn-primary" onClick={submitEssay}>
                提交存档
              </button>
              {submissions.length > 0 ? (
                <div className="small muted">已存档 {submissions.length} 份主观题作答</div>
              ) : null}
            </div>
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
