import { useEffect, useState } from "react";
import { Check, Flame, Pause, Play, Plus, RotateCcw, Sparkles, Wind } from "lucide-react";
import { api } from "../api";
import { useResource } from "../useResource";
import type { DashboardData } from "../types";
import {
  Bar,
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Metric,
  ModalDialog,
  Pill,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const DESK_TABS = [
  { id: "schedule", label: "今日排程与打卡" },
  { id: "focus", label: "番茄专注与心流" },
  { id: "curve", label: "五维打分与成长曲线" },
  { id: "review", label: "晚间复盘与心晴急救" },
];

function FiveDimRadar({ scores }: { scores: { label: string; value: number; max: number }[] }) {
  const cx = 130;
  const cy = 118;
  const r = 74;
  const angles = scores.map((_, i) => -Math.PI / 2 + (i * 2 * Math.PI) / scores.length);
  const pt = (idx: number, ratio: number) => {
    const a = angles[idx];
    return `${(cx + Math.cos(a) * r * ratio).toFixed(1)},${(cy + Math.sin(a) * r * ratio).toFixed(1)}`;
  };
  const dataPoly = scores.map((s, i) => pt(i, Math.max(0.12, Math.min(1, s.value / s.max)))).join(" ");

  return (
    <div className="chart-box" aria-label="今日五维能力雷达图">
      <svg viewBox="0 0 260 236" role="img">
        {[0.25, 0.5, 0.75, 1].map((lvl) => (
          <polygon
            key={lvl}
            points={scores.map((_, i) => pt(i, lvl)).join(" ")}
            fill="none"
            stroke="var(--border-strong)"
            strokeOpacity={lvl === 1 ? 0.65 : 0.35}
            strokeWidth={lvl === 1 ? 1.2 : 0.8}
          />
        ))}
        {angles.map((a, i) => (
          <line
            key={i}
            x1={cx}
            y1={cy}
            x2={(cx + Math.cos(a) * r).toFixed(1)}
            y2={(cy + Math.sin(a) * r).toFixed(1)}
            stroke="var(--border)"
            strokeWidth="1"
          />
        ))}
        <polygon
          points={dataPoly}
          fill="var(--primary)"
          fillOpacity="0.18"
          stroke="var(--primary)"
          strokeWidth="2"
        />
        {scores.map((s, i) => {
          const ratio = Math.max(0.12, Math.min(1, s.value / s.max));
          const a = angles[i];
          const lx = cx + Math.cos(a) * (r + 22);
          const ly = cy + Math.sin(a) * (r + 18);
          return (
            <g key={s.label}>
              <circle
                cx={(cx + Math.cos(a) * r * ratio).toFixed(1)}
                cy={(cy + Math.sin(a) * r * ratio).toFixed(1)}
                r="4"
                fill="var(--vermilion)"
                stroke="var(--bg-card)"
                strokeWidth="1.5"
              />
              <text
                x={lx.toFixed(1)}
                y={ly.toFixed(1)}
                textAnchor="middle"
                dominantBaseline="middle"
                fill="var(--text-secondary)"
                fontSize="11.5"
                fontWeight="600"
              >
                {s.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function GrowthLineChart({ points }: { points: any[] }) {
  const slice = points.slice(-7);
  if (slice.length < 2) return null;
  const values = slice.map((p) => Number(p.total_pred_score ?? 0));
  const minV = Math.floor(Math.min(...values) - 10);
  const maxV = Math.ceil(Math.max(...values) + 10);
  const span = Math.max(20, maxV - minV);
  const left = 40;
  const right = 398;
  const top = 16;
  const bottom = 148;
  const w = right - left;
  const h = bottom - top;

  const coords = slice.map((p, i) => {
    const x = left + (i / (slice.length - 1)) * w;
    const y = bottom - ((Number(p.total_pred_score ?? 0) - minV) / span) * h;
    return { x, y, v: Number(p.total_pred_score ?? 0), d: String(p.snapshot_date ?? "").slice(5) };
  });

  const linePath = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L${right},${bottom} L${left},${bottom} Z`;

  return (
    <div className="chart-box" aria-label="预估总分成长折线图">
      <svg viewBox="0 0 420 176" role="img">
        {[0, 0.5, 1].map((t) => {
          const y = bottom - t * h;
          const val = Math.round(minV + t * span);
          return (
            <g key={t}>
              <line x1={left} y1={y} x2={right} y2={y} stroke="var(--border)" strokeDasharray={t === 0 ? undefined : "3 3"} />
              <text x={left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="var(--text-tertiary)">{val}</text>
            </g>
          );
        })}
        <path d={areaPath} fill="var(--primary)" fillOpacity="0.12" />
        <path d={linePath} fill="none" stroke="var(--primary)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        {coords.map((c, idx) => (
          <g key={idx}>
            <circle cx={c.x} cy={c.y} r="4.2" fill="var(--bg-elevated)" stroke="var(--vermilion)" strokeWidth="2.2" />
            <text x={c.x} y={c.y - 10} textAnchor="middle" fontSize="10.5" fontWeight="650" fill="var(--text-primary)">{c.v}</text>
            <text x={c.x} y={bottom + 18} textAnchor="middle" fontSize="10.5" fill="var(--text-tertiary)">{c.d}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}

export default function DeskTodayView() {
  const [tab, setTab] = useState("schedule");
  const { data, loading, error, reload } = useResource<DashboardData>(() => api.get("/api/dashboard"), []);

  const [pomoSec, setPomoSec] = useState(45 * 60);
  const [pomoRun, setPomoRun] = useState(false);
  const [pomoSubject, setPomoSubject] = useState("数学二");
  const [pomoPlanned, setPomoPlanned] = useState(45);

  const [taskOpen, setTaskOpen] = useState(false);
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [newTaskSubject, setNewTaskSubject] = useState("数学二");
  const [newTaskSlot, setNewTaskSlot] = useState("deep");
  const [newTaskPeriod, setNewTaskPeriod] = useState("08:30-10:00");
  const [newTaskMin, setNewTaskMin] = useState(60);

  const [reviewOpen, setReviewOpen] = useState(false);
  const [mood, setMood] = useState("平稳");
  const [blocker, setBlocker] = useState("");
  const [nextFix, setNextFix] = useState("");
  const [autoFlags, setAutoFlags] = useState<string[]>([]);
  const [scoreExec, setScoreExec] = useState(80);
  const [scoreFocus, setScoreFocus] = useState(80);
  const [scoreNet, setScoreNet] = useState(78);
  const [scoreHab, setScoreHab] = useState(80);
  const [scoreRefl, setScoreRefl] = useState(76);

  const [breathRunning, setBreathRunning] = useState(false);
  const [breathSec, setBreathSec] = useState(0);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!pomoRun) return;
    const t = window.setInterval(() => {
      setPomoSec((s) => (s > 0 ? s - 1 : 0));
    }, 1000);
    return () => window.clearInterval(t);
  }, [pomoRun]);

  useEffect(() => {
    if (!breathRunning) return;
    const t = window.setInterval(() => setBreathSec((s) => (s + 1) % 19), 1000);
    return () => window.clearInterval(t);
  }, [breathRunning]);

  const openReviewModal = async () => {
    setReviewOpen(true);
    try {
      const auto = await api.get<any>("/api/reviews/auto-score");
      if (auto?.scores) {
        setScoreExec(auto.scores.score_execution ?? 80);
        setScoreFocus(auto.scores.score_focus ?? 80);
        setScoreNet(auto.scores.score_net_gain ?? 78);
        setScoreHab(auto.scores.score_habits ?? 80);
        setScoreRefl(auto.scores.score_reflection ?? 76);
      }
      setAutoFlags(auto?.fake_effort_flags ?? []);
    } catch {
      /* 保留默认值 */
    }
  };

  const toggleTask = async (taskId: string) => {
    try {
      await api.post("/api/tasks/toggle", { task_id: taskId });
      reload();
    } catch (e: any) {
      setNotice(e?.message || "更新任务失败");
    }
  };

  const toggleHabit = async (habitId: string) => {
    try {
      await api.post("/api/habits/toggle", { habit_id: habitId });
      reload();
    } catch (e: any) {
      setNotice(e?.message || "更新习惯失败");
    }
  };

  const useVoucher = async (habitId: string) => {
    try {
      const res = await api.post<any>("/api/habits/rest-voucher", { habit_id: habitId });
      setNotice(res?.message || "已使用休息券保住不断签");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "操作失败");
    }
  };

  const handleCreateTask = async () => {
    if (!newTaskTitle.trim()) return;
    try {
      await api.post("/api/tasks", {
        title: newTaskTitle.trim(),
        subject: newTaskSubject,
        slot_type: newTaskSlot,
        period_label: newTaskPeriod,
        est_minutes: Number(newTaskMin) || 45,
        priority_tier: "core",
      });
      setNewTaskTitle("");
      setTaskOpen(false);
      setNotice("任务已加入今日日程");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "新增任务失败");
    }
  };

  const addIcebreakerTask = async () => {
    try {
      await api.post("/api/tasks", {
        title: "5 分钟破冰：重做 1 道旧错题到卡壳步",
        subject: "数学",
        slot_type: "fragment",
        period_label: "即刻启动",
        est_minutes: 5,
        priority_tier: "core",
      });
      setNotice("已加入 5 分钟破冰微任务，做完就算今日不断线");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "添加失败");
    }
  };

  const completePomodoro = async () => {
    try {
      await api.post("/api/pomodoro/complete", {
        subject: pomoSubject,
        planned_minutes: pomoPlanned,
        actual_minutes: Math.max(1, Math.round((pomoPlanned * 60 - pomoSec) / 60) || pomoPlanned),
      });
      setPomoRun(false);
      setPomoSec(pomoPlanned * 60);
      setNotice("已记录一次专注番茄");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "记录失败");
    }
  };

  const saveReview = async () => {
    try {
      await api.post("/api/reviews", {
        score_execution: scoreExec,
        score_focus: scoreFocus,
        score_net_gain: scoreNet,
        score_habits: scoreHab,
        score_reflection: scoreRefl,
        mood,
        blocker_text: blocker.trim(),
        next_day_fix: nextFix.trim(),
        fake_effort_flags: autoFlags,
      });
      setReviewOpen(false);
      setNotice("晚间复盘已保存并刷新今日综合分");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "保存复盘失败");
    }
  };

  if (loading && !data) return <Loading label="正在打开今日书桌…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无书桌数据。</Empty>;

  const m = data.metrics;
  const rev = data.today_review;
  const mm = String(Math.floor(pomoSec / 60)).padStart(2, "0");
  const ss = String(pomoSec % 60).padStart(2, "0");
  const curve = data.growth_curve ?? [];

  const radius = 98;
  const circumference = 2 * Math.PI * radius;
  const totalSec = Math.max(1, pomoPlanned * 60);
  const progress = Math.max(0, Math.min(1, pomoSec / totalSec));
  const dashOffset = circumference * (1 - progress);

  const radarScores = [
    { label: "达成", value: rev?.score_execution ?? 80, max: 100 },
    { label: "专注", value: rev?.score_focus ?? 78, max: 100 },
    { label: "净增", value: rev?.score_net_gain ?? 76, max: 100 },
    { label: "习惯", value: rev?.score_habits ?? 82, max: 100 },
    { label: "复盘", value: rev?.score_reflection ?? 76, max: 100 },
  ];

  const breathPhase =
    breathSec < 4 ? `吸气（${4 - breathSec} 秒）` : breathSec < 11 ? `屏息（${11 - breathSec} 秒）` : `呼气（${19 - breathSec} 秒）`;

  return (
    <div className="view">
      <div className="view-head">
        <h2>今日书桌</h2>
        <div className="actions-row">
          <button type="button" className="btn btn-sm" onClick={() => setTaskOpen(true)}>
            <Plus size={14} />
            新增任务
          </button>
          <button type="button" className="btn btn-vermilion btn-sm" onClick={openReviewModal}>
            晚间复盘
          </button>
        </div>
      </div>

      <div className="metrics-row">
        <Metric label="距初试" value={`${m.days_to_exam ?? "--"} 天`} />
        <Metric label="今日综合分" value={m.today_total_score ?? "--"} accent />
        <Metric label="待重刷错题" value={m.open_errors} />
        <Metric label="待背单词" value={m.due_vocab} />
        <Metric label="未销项盲区" value={m.open_gaps} />
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>
            关闭
          </button>
        </div>
      ) : null}

      <Tabs idPrefix="desk" tabs={DESK_TABS} value={tab} onChange={setTab} label="今日书桌模块" />

      <TabPanel idPrefix="desk" id="schedule" active={tab === "schedule"}>
        <div className="grid-2">
          <FrameSection title="生物钟日程">
            <div className="stack-sm">
              {data.tasks.map((t) => {
                const isDone = Boolean(t.done || t.status === "done");
                const isDeep = t.slot_type !== "fragment";
                return (
                  <div key={t.id} className={`task-item${isDone ? " done" : ""}`}>
                    <div className="row grow">
                      <button
                        type="button"
                        className="task-check"
                        aria-pressed={isDone}
                        aria-label={isDone ? `取消完成 ${t.title}` : `完成 ${t.title}`}
                        onClick={() => toggleTask(t.id)}
                      >
                        {isDone ? <Check size={13} strokeWidth={3} /> : null}
                      </button>
                      <div className="grow">
                        <div className="task-title">{t.title}</div>
                        <div className="small muted num">
                          {t.period_label || (isDeep ? "黄金整块" : "通勤碎片")} · {t.subject}
                        </div>
                      </div>
                    </div>
                    <Pill tone={isDeep ? "primary" : "warning"}>{isDeep ? "整块" : "碎片"}</Pill>
                  </div>
                );
              })}
            </div>
          </FrameSection>

          <FrameSection title="微习惯打卡">
            <div className="stack-sm">
              {data.habits.map((h: any) => (
                <div key={h.id} className="task-item">
                  <div className="grow">
                    <div className="task-title">{h.title}</div>
                    {h.subject ? <div className="tiny muted">{h.subject}</div> : null}
                  </div>
                  <div className="actions-row">
                    {!h.completed ? (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => useVoucher(h.id)}>
                        {h.rest_voucher_used ? "已护签" : "休息券"}
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="habit-stamp"
                      aria-pressed={Boolean(h.completed)}
                      onClick={() => toggleHabit(h.id)}
                    >
                      {h.completed ? "已印" : "打卡"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="desk" id="focus" active={tab === "focus"}>
        <FrameSection
          title={
            <span className="row">
              <Flame size={15} />
              番茄专注表盘
            </span>
          }
        >
          <div className="pomo-stage">
            <div className="pomo-dial" aria-label={`倒计时 ${mm}:${ss}`}>
              <svg viewBox="0 0 220 220">
                <circle cx="110" cy="110" r={radius} fill="none" stroke="var(--border)" strokeWidth="10" />
                <circle
                  cx="110"
                  cy="110"
                  r={radius}
                  fill="none"
                  stroke={pomoRun ? "var(--vermilion)" : "var(--primary)"}
                  strokeWidth="10"
                  strokeLinecap="round"
                  strokeDasharray={circumference}
                  strokeDashoffset={dashOffset}
                  style={{ transition: "stroke-dashoffset 0.35s ease" }}
                />
              </svg>
              <div className="pomo-dial-readout">
                <span className="pomo-time">{mm}:{ss}</span>
                <span className="small muted">{pomoSubject}</span>
              </div>
            </div>

            <div className="stack">
              <div className="row wrap">
                <select className="select" style={{ width: 150 }} value={pomoSubject} onChange={(e) => setPomoSubject(e.target.value)}>
                  <option value="数学二">数学二</option>
                  <option value="英语二">英语二</option>
                  <option value="政治">政治</option>
                  <option value="专业课">专业课</option>
                </select>
                {[25, 45, 90].map((min) => (
                  <button
                    key={min}
                    type="button"
                    className={`btn btn-sm${pomoPlanned === min ? " btn-primary" : ""}`}
                    onClick={() => {
                      setPomoRun(false);
                      setPomoPlanned(min);
                      setPomoSec(min * 60);
                    }}
                  >
                    {min} 分钟
                  </button>
                ))}
              </div>
              <div className="actions-row">
                <button type="button" className="btn btn-vermilion" onClick={() => setPomoRun((v) => !v)}>
                  {pomoRun ? <Pause size={15} /> : <Play size={15} />}
                  {pomoRun ? "暂停" : "开始专注"}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setPomoRun(false);
                    setPomoSec(pomoPlanned * 60);
                  }}
                >
                  <RotateCcw size={15} />
                  重置
                </button>
                <button type="button" className="btn" onClick={completePomodoro}>
                  记为已完成
                </button>
              </div>
              <div className="card-inner is-subtle row-between">
                <span className="small muted">今日累计专注</span>
                <strong className="num">
                  {data.pomodoro_today.count} 个番茄 · {data.pomodoro_today.actual_minutes} 分钟
                </strong>
              </div>
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="desk" id="curve" active={tab === "curve"}>
        <div className="grid-2">
          <FrameSection title="今日五维能力雷达">
            <div className="stack">
              <FiveDimRadar scores={radarScores} />
              <div className="stack-sm">
                <Bar label="计划达成度" value={rev?.score_execution ?? 80} max={100} />
                <Bar label="有效专注度" value={rev?.score_focus ?? 78} max={100} />
                <Bar label="知识净增度" value={rev?.score_net_gain ?? 76} max={100} tone="success" />
                <Bar label="习惯达标度" value={rev?.score_habits ?? 82} max={100} />
                <Bar label="复盘质量分" value={rev?.score_reflection ?? 76} max={100} tone="warning" />
              </div>
            </div>
          </FrameSection>

          <FrameSection title="预估总分成长曲线">
            {curve.length === 0 ? (
              <Empty>暂无成长曲线数据。</Empty>
            ) : (
              <div className="stack">
                <GrowthLineChart points={curve} />
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>日期</th>
                        <th className="num">预估总分</th>
                        <th className="num">掌握率</th>
                        <th className="num">待改错题</th>
                      </tr>
                    </thead>
                    <tbody>
                      {curve.slice(-7).map((pt: any, idx: number) => (
                        <tr key={pt.snapshot_date ?? idx}>
                          <td className="num">{pt.snapshot_date}</td>
                          <td className="num"><strong>{pt.total_pred_score}</strong></td>
                          <td className="num">{Math.round((pt.mastery_ratio ?? 0) * 100)}%</td>
                          <td className="num">{pt.open_error_count ?? "--"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="desk" id="review" active={tab === "review"}>
        <div className="grid-2">
          <FrameSection
            title="晚间复盘时间线"
            actions={
              <button type="button" className="btn btn-primary btn-sm" onClick={openReviewModal}>
                填写今日复盘
              </button>
            }
          >
            {(data.recent_reviews ?? []).length === 0 ? (
              <Empty>暂无复盘记录。</Empty>
            ) : (
              <div className="timeline">
                {(data.recent_reviews ?? []).map((r: any, idx: number) => (
                  <div key={r.id ?? idx} className={`timeline-item${idx === 0 ? " vermilion" : " past"}`}>
                    <div className="row-between">
                      <strong className="num">{r.review_date}</strong>
                      <Pill tone="primary">{r.total_score ?? "--"} 分</Pill>
                    </div>
                    <div className="small" style={{ marginTop: 4 }}>卡点：{r.blocker_text || "无记录"}</div>
                    <div className="small muted">改进：{r.next_day_fix || "保持节奏"}</div>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>

          <FrameSection
            title={
              <span className="row">
                <Sparkles size={15} />
                心晴急救箱
              </span>
            }
          >
            <div className="stack-sm">
              <div className="card-inner row-between">
                <div className="row">
                  <Wind size={16} color="var(--primary)" />
                  <div>
                    <strong>4-7-8 呼吸放松节奏器</strong>
                    <div className="small muted">{breathRunning ? breathPhase : "吸气 4 秒 · 屏息 7 秒 · 呼气 8 秒"}</div>
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setBreathRunning((v) => !v);
                    setBreathSec(0);
                  }}
                >
                  {breathRunning ? "停止" : "开始引导"}
                </button>
              </div>
              <div className="card-inner row-between">
                <div>
                  <strong>5 分钟破冰微启动</strong>
                  <div className="small muted">学不进去时先只做 1 道旧错题，破冰后自然进入整块。</div>
                </div>
                <button type="button" className="btn btn-sm" onClick={addIcebreakerTask}>
                  一键加入
                </button>
              </div>
              <TutorActionButton
                role="planner"
                domain="macro_policy"
                prompt="我今天有些焦虑拖延，请给我一份 15 分钟内可以立刻破冰的最小复习清单。"
                label="找导师聊聊心态"
                variant="primary"
              />
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <ModalDialog
        open={taskOpen}
        onClose={() => setTaskOpen(false)}
        title="新增今日任务"
        actions={
          <>
            <button type="button" className="btn" onClick={() => setTaskOpen(false)}>取消</button>
            <button type="button" className="btn btn-primary" onClick={handleCreateTask}>添加</button>
          </>
        }
      >
        <div className="stack-sm">
          <label className="field"><span>任务内容</span><input className="input" value={newTaskTitle} onChange={(e) => setNewTaskTitle(e.target.value)} /></label>
          <div className="form-grid-2">
            <label className="field"><span>科目</span><input className="input" value={newTaskSubject} onChange={(e) => setNewTaskSubject(e.target.value)} /></label>
            <label className="field"><span>类型</span><select className="select" value={newTaskSlot} onChange={(e) => setNewTaskSlot(e.target.value)}><option value="deep">整块专注</option><option value="fragment">碎片任务</option></select></label>
            <label className="field"><span>时段</span><input className="input" value={newTaskPeriod} onChange={(e) => setNewTaskPeriod(e.target.value)} /></label>
            <label className="field"><span>预计分钟</span><input className="input num" type="number" value={newTaskMin} onChange={(e) => setNewTaskMin(Number(e.target.value))} /></label>
          </div>
        </div>
      </ModalDialog>

      <ModalDialog
        open={reviewOpen}
        onClose={() => setReviewOpen(false)}
        title="晚间复盘（已预填客观五维分）"
        actions={
          <>
            <button type="button" className="btn" onClick={() => setReviewOpen(false)}>取消</button>
            <button type="button" className="btn btn-primary" onClick={saveReview}>保存复盘</button>
          </>
        }
      >
        <div className="stack-sm">
          {autoFlags.length > 0 ? (
            <div className="notice warning small">{autoFlags.join("；")}</div>
          ) : null}
          <div className="form-grid-3">
            <label className="field"><span>达成（0-100）</span><input className="input num" type="number" min={0} max={100} value={scoreExec} onChange={(e) => setScoreExec(Number(e.target.value))} /></label>
            <label className="field"><span>专注（0-100）</span><input className="input num" type="number" min={0} max={100} value={scoreFocus} onChange={(e) => setScoreFocus(Number(e.target.value))} /></label>
            <label className="field"><span>净增（0-100）</span><input className="input num" type="number" min={0} max={100} value={scoreNet} onChange={(e) => setScoreNet(Number(e.target.value))} /></label>
            <label className="field"><span>习惯（0-100）</span><input className="input num" type="number" min={0} max={100} value={scoreHab} onChange={(e) => setScoreHab(Number(e.target.value))} /></label>
            <label className="field"><span>复盘（0-100）</span><input className="input num" type="number" min={0} max={100} value={scoreRefl} onChange={(e) => setScoreRefl(Number(e.target.value))} /></label>
            <label className="field"><span>今日心态</span><select className="select" value={mood} onChange={(e) => setMood(e.target.value)}><option value="充实">充实</option><option value="平稳">平稳</option><option value="疲惫">疲惫</option><option value="焦虑">焦虑</option></select></label>
          </div>
          <label className="field"><span>今天真正卡住的地方</span><textarea className="textarea" rows={3} value={blocker} onChange={(e) => setBlocker(e.target.value)} /></label>
          <label className="field"><span>明日具体改进动作</span><textarea className="textarea" rows={2} value={nextFix} onChange={(e) => setNextFix(e.target.value)} /></label>
        </div>
      </ModalDialog>
    </div>
  );
}
