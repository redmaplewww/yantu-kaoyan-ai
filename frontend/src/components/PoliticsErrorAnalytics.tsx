import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import type {
  PoliticsAnalyticsChapterRow,
  PoliticsAnalyticsPayload,
  PoliticsAnalyticsTrendPoint,
} from "../types";
import {
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Metric,
  Pill,
  TutorActionButton,
} from "./ui";

const pad2 = (n: number) => String(n).padStart(2, "0");
const pad3 = (n: number) => String(n).padStart(3, "0");

function ChapterErrorSvgChart({
  chapters,
  onDrillChapter,
}: {
  chapters: PoliticsAnalyticsChapterRow[];
  onDrillChapter: (chapterNo: number) => void;
}) {
  const active = chapters.filter((c) => c.wrong_unique > 0 || c.done > 0);
  const rows = (active.length ? active : chapters.slice(0, 6))
    .slice()
    .sort((a, b) => b.wrong_unmastered - a.wrong_unmastered || b.wrong_hits - a.wrong_hits || a.no - b.no)
    .slice(0, 10);

  const maxWrong = Math.max(1, ...rows.map((r) => r.wrong_unique));
  const rowH = 28;
  const topPad = 14;
  const labelW = 132;
  const barMaxW = 210;
  const rightW = 92;
  const svgW = labelW + barMaxW + rightW;
  const svgH = topPad + rows.length * rowH + 14;

  return (
    <div className="pol-stat-chart-wrap">
      <svg
        viewBox={`0 0 ${svgW} ${svgH}`}
        role="img"
        aria-label="各章节错题分布条形图"
        className="pol-stat-svg"
      >
        {rows.map((r, i) => {
          const y = topPad + i * rowH;
          const unmW = (r.wrong_unmastered / maxWrong) * barMaxW;
          const mastCount = Math.max(0, r.wrong_unique - r.wrong_unmastered);
          const mastW = (mastCount / maxWrong) * barMaxW;
          const shortTitle = `${pad2(r.no)} ${r.title}`.slice(0, 10);
          return (
            <g
              key={r.no}
              className="pol-stat-bar-row"
              onClick={() => onDrillChapter(r.no)}
              style={{ cursor: "pointer" }}
            >
              <text
                x={labelW - 8}
                y={y + 14}
                textAnchor="end"
                fontSize="11.5"
                fill="var(--text-secondary)"
              >
                {shortTitle}
              </text>
              <rect
                x={labelW}
                y={y + 4}
                width={barMaxW}
                height={14}
                rx={4}
                fill="var(--bg-subtle)"
              />
              {unmW > 0 ? (
                <rect
                  x={labelW}
                  y={y + 4}
                  width={Math.max(4, unmW)}
                  height={14}
                  rx={4}
                  fill="var(--vermilion)"
                />
              ) : null}
              {mastW > 0 ? (
                <rect
                  x={labelW + unmW}
                  y={y + 4}
                  width={Math.max(4, mastW)}
                  height={14}
                  rx={4}
                  fill="var(--ochre)"
                  fillOpacity={0.8}
                />
              ) : null}
              <text
                x={labelW + barMaxW + 8}
                y={y + 14}
                fontSize="11"
                fill="var(--text-primary)"
              >
                {r.wrong_unique > 0
                  ? `错 ${r.wrong_unmastered}/${r.wrong_unique}`
                  : `已做 ${r.done}`}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="pol-stat-legend tiny muted" aria-hidden="true">
        <span>
          <i className="pol-stat-swatch is-danger" /> 未掌握错题
        </span>
        <span>
          <i className="pol-stat-swatch is-warning" /> 已掌握历史错题
        </span>
        <span>点击柱条可直接去刷该章</span>
      </div>
    </div>
  );
}

function TypeAndTrackSvgChart({ data }: { data: PoliticsAnalyticsPayload }) {
  const { by_type, error_cause_breakdown } = data;
  const trackA = error_cause_breakdown.track_counts.A ?? 0;
  const trackB = error_cause_breakdown.track_counts.B ?? 0;
  const trackOther = error_cause_breakdown.track_counts.other ?? 0;
  const trackTotal = Math.max(1, trackA + trackB + trackOther);

  const aPct = Math.round((trackA / trackTotal) * 100);
  const bPct = Math.round((trackB / trackTotal) * 100);
  const barW = 300;
  const aW = (trackA / trackTotal) * barW;
  const bW = (trackB / trackTotal) * barW;
  const oW = (trackOther / trackTotal) * barW;

  return (
    <div className="stack">
      <div className="stack-sm">
        <div className="small muted">单选与多选正确率对比</div>
        <svg
          viewBox="0 0 380 86"
          role="img"
          aria-label="单选与多选正确率对比图"
          className="pol-stat-svg"
        >
          {by_type.map((row, idx) => {
            const y = 10 + idx * 36;
            const fillW = (row.accuracy / 100) * 210;
            return (
              <g key={row.type}>
                <text x={0} y={y + 14} fontSize="12" fontWeight="600" fill="var(--text-primary)">
                  {row.type}
                </text>
                <rect x={44} y={y + 2} width={210} height={16} rx={5} fill="var(--bg-subtle)" />
                {fillW > 0 ? (
                  <rect
                    x={44}
                    y={y + 2}
                    width={Math.max(4, fillW)}
                    height={16}
                    rx={5}
                    fill={row.type === "多选" ? "var(--vermilion)" : "var(--primary)"}
                  />
                ) : null}
                <text x={262} y={y + 14} fontSize="11.5" fill="var(--text-secondary)">
                  {row.done ? `${row.accuracy}% (${row.correct}/${row.done})` : "未作答"}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <div className="stack-sm">
        <div className="row-between">
          <span className="small muted">政治错因双轨分类（A/B 轨道）</span>
          <span className="tiny muted num">共 {error_cause_breakdown.total_count} 条错题归档</span>
        </div>
        <svg
          viewBox="0 0 340 44"
          role="img"
          aria-label="A类与B类错因占比图"
          className="pol-stat-svg"
        >
          <rect x={0} y={6} width={barW} height={18} rx={6} fill="var(--bg-subtle)" />
          {trackA > 0 ? (
            <rect x={0} y={6} width={aW} height={18} rx={6} fill="var(--vermilion)" />
          ) : null}
          {trackB > 0 ? (
            <rect x={aW} y={6} width={bW} height={18} rx={2} fill="var(--primary)" />
          ) : null}
          {trackOther > 0 ? (
            <rect x={aW + bW} y={6} width={oW} height={18} rx={2} fill="var(--ochre)" />
          ) : null}
          <text x={0} y={39} fontSize="11" fill="var(--text-secondary)">
            A 类表述有误 {trackA}（{trackA + trackB + trackOther ? aPct : 0}%） · B 类表述对但无关{" "}
            {trackB}（{trackA + trackB + trackOther ? bPct : 0}%）
          </text>
        </svg>
      </div>
    </div>
  );
}

function DailyTrendSvgChart({ trend }: { trend: PoliticsAnalyticsTrendPoint[] }) {
  if (!trend.length) return null;
  const left = 36;
  const right = 404;
  const top = 16;
  const bottom = 132;
  const w = right - left;
  const h = bottom - top;
  const maxDone = Math.max(1, ...trend.map((p) => p.done));

  const coords = trend.map((p, idx) => {
    const x = trend.length === 1 ? left + w / 2 : left + (idx / (trend.length - 1)) * w;
    const yAcc = bottom - (p.accuracy / 100) * h;
    const barH = (p.done / maxDone) * (h * 0.65);
    return { x, yAcc, barH, p };
  });

  const linePath = coords
    .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.yAcc.toFixed(1)}`)
    .join(" ");

  return (
    <div className="pol-stat-chart-wrap">
      <svg viewBox="0 0 430 162" role="img" aria-label="近期刷题量与正确率趋势图" className="pol-stat-svg">
        {[0, 50, 100].map((val) => {
          const y = bottom - (val / 100) * h;
          return (
            <g key={val}>
              <line
                x1={left}
                y1={y}
                x2={right}
                y2={y}
                stroke="var(--border)"
                strokeDasharray={val === 0 ? undefined : "3 3"}
              />
              <text x={left - 6} y={y + 4} textAnchor="end" fontSize="10.5" fill="var(--text-tertiary)">
                {val}%
              </text>
            </g>
          );
        })}
        {coords.map((c, idx) => (
          <rect
            key={`bar-${idx}`}
            x={c.x - 9}
            y={bottom - c.barH}
            width={18}
            height={c.barH}
            rx={3}
            fill="var(--primary)"
            fillOpacity={0.22}
          />
        ))}
        {coords.length > 1 ? (
          <path
            d={linePath}
            fill="none"
            stroke="var(--vermilion)"
            strokeWidth={2.2}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ) : null}
        {coords.map((c, idx) => (
          <g key={`pt-${idx}`}>
            <circle
              cx={c.x}
              cy={c.yAcc}
              r={4}
              fill="var(--bg-elevated)"
              stroke="var(--vermilion)"
              strokeWidth={2}
            />
            <text x={c.x} y={c.yAcc - 8} textAnchor="middle" fontSize="10" fill="var(--text-primary)">
              {Math.round(c.p.accuracy)}%
            </text>
            <text x={c.x} y={bottom + 16} textAnchor="middle" fontSize="10" fill="var(--text-tertiary)">
              {c.p.date}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

function buildDiagnosisPrompt(data: PoliticsAnalyticsPayload): string {
  const s = data.summary;
  const weakCh = data.weakest_chapters
    .slice(0, 3)
    .map((c) => `第${pad2(c.no)}章 ${c.title}（未掌握 ${c.wrong_unmastered} 题 / 累计错 ${c.wrong_hits} 次）`)
    .join("；");
  const weakKp = data.by_knowledge
    .slice(0, 5)
    .map((k) => `${k.title}（错 ${k.wrong_hits} 次）`)
    .join("、");
  const tracks = data.error_cause_breakdown.track_counts;
  return [
    "请结合我当前的政治帽子题 500 题库个人错误统计，给出针对性纠偏计划与易混点排雷：",
    `累计刷题 ${s.done}/${s.total_questions}，总体正确率 ${s.accuracy}%，未掌握错题 ${s.wrong_unmastered} 题（累计错选 ${s.wrong_hits_total} 次）。`,
    weakCh ? `当前最薄弱章节：${weakCh}。` : "暂无明显薄弱章节，请先帮我规划高频帽子题刷题顺序。",
    weakKp ? `高频出错知识点：${weakKp}。` : "",
    `既有政治错题 A/B 轨道分布：A 类表述错 ${tracks.A} 次，B 类无关项 ${tracks.B} 次。`,
  ]
    .filter(Boolean)
    .join("\n");
}

export default function PoliticsErrorAnalytics({
  refreshKey,
  onDrillChapter,
  onDrillQuestion,
}: {
  refreshKey?: number;
  onDrillChapter: (chapterNo: number) => void;
  onDrillQuestion: (questionId: number, wrongOnly?: boolean) => void;
}) {
  const [onlyWrongChapters, setOnlyWrongChapters] = useState(false);
  const { data, loading, error, reload } = useResource<PoliticsAnalyticsPayload>(
    () => api.get("/api/politics/bank/analytics"),
    [refreshKey],
  );

  if (loading && !data) return <Loading label="正在汇总政治错误统计…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;
  if (!data) return <Empty>暂无政治错题统计数据。</Empty>;

  const { summary, by_chapter, by_knowledge, top_wrong_questions, daily_trend } = data;
  const displayedChapters = onlyWrongChapters
    ? by_chapter.filter((c) => c.wrong_unique > 0)
    : by_chapter;

  return (
    <div className="stack">
      <div className="row-between">
        <div className="metrics-row pol-stat-metrics">
          <Metric label="累计刷题" value={`${summary.done}/${summary.total_questions}`} />
          <Metric label="总体正确率" value={`${summary.accuracy}%`} />
          <Metric
            label="未掌握错题"
            value={summary.wrong_unmastered}
            note={summary.wrong_unique ? `累计 ${summary.wrong_unique} 题 · 已攻克 ${summary.mastery_rate}%` : undefined}
            accent={summary.wrong_unmastered > 0}
          />
          <Metric label="累计错选人次" value={summary.wrong_hits_total} />
        </div>
      </div>

      <div className="row-between">
        <div className="actions-row">
          <TutorActionButton
            role="politics_guard"
            domain="politics"
            prompt={buildDiagnosisPrompt(data)}
            label="让 AI 诊断我的政治短板"
            variant="primary"
          />
          <button type="button" className="btn btn-sm" onClick={reload}>
            刷新统计
          </button>
        </div>
      </div>

      <div className="grid-2">
        <FrameSection title="各章节错题分布图">
          <ChapterErrorSvgChart chapters={by_chapter} onDrillChapter={onDrillChapter} />
        </FrameSection>

        <FrameSection title="题型正确率与 A/B 错因分类图">
          <TypeAndTrackSvgChart data={data} />
        </FrameSection>
      </div>

      {daily_trend.length > 0 ? (
        <FrameSection title="近期刷题量与正确率趋势">
          <DailyTrendSvgChart trend={daily_trend} />
        </FrameSection>
      ) : null}

      <FrameSection
        title="全章节错误统计表"
        actions={
          <label className="pol517-check-label">
            <input
              type="checkbox"
              checked={onlyWrongChapters}
              onChange={(e) => setOnlyWrongChapters(e.target.checked)}
            />
            <span>仅看有错题章节</span>
          </label>
        }
      >
        {displayedChapters.length === 0 ? (
          <Empty>当前没有包含错题的章节，继续保持。</Empty>
        ) : (
          <div className="pol-stat-table-scroll">
            <table className="pol-stat-table">
              <caption className="pol517-sr-only">政治帽子题 500 题库分章节刷题与错题统计表</caption>
              <thead>
                <tr>
                  <th scope="col">科目</th>
                  <th scope="col">章节</th>
                  <th scope="col">已做 / 总题</th>
                  <th scope="col">未掌握错题</th>
                  <th scope="col">累计错次</th>
                  <th scope="col">正确率</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {displayedChapters.map((c) => (
                  <tr key={c.no}>
                    <td>{c.subject}</td>
                    <td>
                      {pad2(c.no)} {c.title}
                    </td>
                    <td className="num">
                      {c.done}/{c.total}
                    </td>
                    <td className="num">
                      {c.wrong_unmastered > 0 ? (
                        <Pill tone="danger">{c.wrong_unmastered}</Pill>
                      ) : (
                        <span className="muted">0</span>
                      )}
                    </td>
                    <td className="num">{c.wrong_hits}</td>
                    <td className="num">{c.done ? `${c.accuracy}%` : "--"}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => onDrillChapter(c.no)}
                      >
                        刷本章
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </FrameSection>

      <div className="grid-2">
        <FrameSection title="高频错题明细表">
          {top_wrong_questions.length === 0 ? (
            <Empty>还没有错题记录，在「帽子题 500 题库」作答后会自动汇总于此。</Empty>
          ) : (
            <div className="pol-stat-table-scroll">
              <table className="pol-stat-table">
                <caption className="pol517-sr-only">个人高频错题列表</caption>
                <thead>
                  <tr>
                    <th scope="col">题号</th>
                    <th scope="col">题目与章节</th>
                    <th scope="col">错次</th>
                    <th scope="col">状态</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {top_wrong_questions.map((item) => (
                    <tr key={item.id}>
                      <td className="num">#{pad3(item.id)}</td>
                      <td>
                        <div className="pol-stat-stem">{item.stem}</div>
                        <div className="tiny muted">
                          {item.type} · {item.subject} 第{pad2(item.chapterNo)}章 {item.chapter}
                        </div>
                      </td>
                      <td className="num">{item.wrong_count}</td>
                      <td>
                        <Pill tone={item.mastered ? "success" : "danger"}>
                          {item.mastered ? "已掌握" : "未掌握"}
                        </Pill>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => onDrillQuestion(item.id, !item.mastered)}
                        >
                          去重刷
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </FrameSection>

        <FrameSection title="薄弱知识点排行">
          {by_knowledge.length === 0 ? (
            <Empty>暂无错题知识点分布。</Empty>
          ) : (
            <div className="stack-sm">
              {by_knowledge.map((kp) => (
                <div key={`${kp.kp_no}-${kp.title}`} className="card-inner row-between">
                  <div>
                    <strong className="small">
                      知识点 {pad3(kp.kp_no)} {kp.title}
                    </strong>
                    <div className="tiny muted">
                      {kp.subject} · 第{pad2(kp.chapter_no)}章 {kp.chapter}
                    </div>
                  </div>
                  <div className="actions-row">
                    <Pill tone={kp.wrong_unmastered > 0 ? "danger" : "warning"}>
                      错 {kp.wrong_hits} 次
                    </Pill>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => onDrillChapter(kp.chapter_no)}
                    >
                      刷本章
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </div>
    </div>
  );
}
