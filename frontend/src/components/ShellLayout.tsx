import { useCallback, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  BookMarked,
  BookOpenText,
  BrainCircuit,
  Compass,
  Database,
  GraduationCap,
  Landmark,
  Moon,
  NotebookPen,
  PanelLeftClose,
  PanelLeftOpen,
  Sigma,
  Sparkles,
  Sun,
  Timer,
  UserRound,
} from "lucide-react";
import { api } from "../api";
import { useResource } from "../useResource";
import type { DashboardData } from "../types";
import TutorDrawer from "./TutorDrawer";
import { TutorLaunchContext } from "./ui";
import type { TutorPrefill } from "./ui";

interface NavItem {
  id: string;
  label: string;
  icon: ReactNode;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: "日常与个人",
    items: [
      { id: "desk", label: "今日书桌", icon: <NotebookPen size={16} /> },
      { id: "profile", label: "个人资料", icon: <UserRound size={16} /> },
    ],
  },
  {
    title: "宏观规划",
    items: [{ id: "macro", label: "择校与规划", icon: <Compass size={16} /> }],
  },
  {
    title: "四科工坊",
    items: [
      { id: "math", label: "数学工坊", icon: <Sigma size={16} /> },
      { id: "english", label: "英语工坊", icon: <BookOpenText size={16} /> },
      { id: "politics", label: "政治工坊", icon: <Landmark size={16} /> },
      { id: "major", label: "专业课工坊", icon: <BookMarked size={16} /> },
    ],
  },
  {
    title: "实战与考后",
    items: [
      { id: "mockexam", label: "全真模考舱", icon: <Timer size={16} /> },
      { id: "reexam", label: "复试与调剂", icon: <GraduationCap size={16} /> },
    ],
  },
  {
    title: "知识库与底座",
    items: [
      { id: "kb", label: "知识库中心", icon: <Database size={16} /> },
      { id: "glassbox", label: "AI 认知与接入", icon: <BrainCircuit size={16} /> },
    ],
  },
];

function findNavMeta(viewId: string): { groupTitle: string; label: string } {
  for (const group of NAV_GROUPS) {
    const hit = group.items.find((it) => it.id === viewId);
    if (hit) return { groupTitle: group.title, label: hit.label };
  }
  return { groupTitle: "日常与个人", label: "今日书桌" };
}

export default function ShellLayout({
  view,
  onNavigate,
  theme,
  onToggleTheme,
  focusMode,
  onToggleFocus,
  tutorOpen,
  onToggleTutor,
  onOpenTutor,
  onCloseTutor,
  children,
}: {
  view: string;
  onNavigate: (id: string) => void;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  focusMode: boolean;
  onToggleFocus: () => void;
  tutorOpen: boolean;
  onToggleTutor: () => void;
  onOpenTutor: () => void;
  onCloseTutor: () => void;
  children: ReactNode;
}) {
  const { data, error, reload } = useResource<DashboardData>(() => api.get("/api/dashboard"), []);
  const [tutorPrefill, setTutorPrefill] = useState<TutorPrefill | null>(null);
  const nonceRef = useRef(0);

  const openTutor = useCallback(
    (prefill?: TutorPrefill) => {
      nonceRef.current += 1;
      setTutorPrefill({ ...(prefill ?? {}), nonce: nonceRef.current });
      onOpenTutor();
    },
    [onOpenTutor],
  );

  const launcher = useMemo(() => ({ openTutor }), [openTutor]);
  const meta = findNavMeta(view);

  const days = data?.days_to_exam;
  const target = data?.target_schools?.[0];
  const progressPct =
    typeof days === "number" ? Math.max(8, Math.min(96, Math.round(((380 - days) / 380) * 100))) : 24;

  const doneCount = (data?.tasks ?? []).filter((t) => Boolean(t.done || t.status === "done")).length;
  const totalCount = (data?.tasks ?? []).length;

  return (
    <TutorLaunchContext.Provider value={launcher}>
      <div
        className={`app-shell${focusMode ? " focus-mode" : ""}${tutorOpen ? " tutor-open" : ""}`}
      >
        <aside className="sidebar" aria-label="书斋导航">
          <div className="sidebar-brand">
            <span className="seal-stamp" aria-hidden="true">
              研
            </span>
            <h1>研途</h1>
          </div>

          <div className="sidebar-bookmark" aria-label="备考目标">
            <div className="bookmark-row">
              <span className="tiny muted">距初试</span>
              <span className="bookmark-days">{days ?? "--"} 天</span>
            </div>
            <div className="bookmark-school" title={target?.school_name ?? "未设置目标院校"}>
              {target?.school_name ?? "前往择校设定目标"}
            </div>
            <div className="bookmark-track" role="presentation">
              <div className="bookmark-fill" style={{ width: `${progressPct}%` }} />
            </div>
          </div>

          <nav className="nav-groups" aria-label="工作台导航">
            {NAV_GROUPS.map((group) => (
              <div key={group.title}>
                <div className="nav-group-title">{group.title}</div>
                <ul className="nav-list">
                  {group.items.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        className="nav-item"
                        aria-current={view === item.id ? "page" : undefined}
                        onClick={() => onNavigate(item.id)}
                      >
                        {item.icon}
                        <span>{item.label}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>

          <div className="sidebar-tools">
            <div className="sidebar-tool-row">
              <button
                type="button"
                className="icon-button"
                aria-label={theme === "light" ? "切换到夜间模式" : "切换到日间模式"}
                onClick={onToggleTheme}
              >
                {theme === "light" ? <Moon size={14} /> : <Sun size={14} />}
                <span>{theme === "light" ? "夜间" : "日间"}</span>
              </button>
              <button
                type="button"
                className="icon-button"
                aria-pressed={focusMode}
                onClick={onToggleFocus}
                title="收起侧栏进入专注模式"
              >
                <PanelLeftClose size={14} />
                <span>专注</span>
              </button>
            </div>
            <div className="sidebar-date num">
              <span>{data?.today ?? "备考日程"}</span>
              <span>{totalCount ? `${doneCount}/${totalCount}` : ""}</span>
            </div>
          </div>
        </aside>

        <div className="workspace-column">
          <header className="workspace-bar">
            <div className="workspace-crumb">
              {focusMode ? (
                <button
                  type="button"
                  className="icon-button"
                  onClick={onToggleFocus}
                  aria-label="展开侧栏"
                >
                  <PanelLeftOpen size={15} />
                  <span>目录</span>
                </button>
              ) : null}
              <span className="crumb-group">{meta.groupTitle}</span>
              <span className="crumb-sep" aria-hidden="true">
                /
              </span>
              <span className="crumb-title">{meta.label}</span>
            </div>

            <div className="workspace-actions">
              {error ? (
                <button type="button" className="btn btn-sm" onClick={reload}>
                  重连本地服务
                </button>
              ) : data ? (
                <>
                  <span className="status-chip">
                    今日综合 <strong>{data.metrics.today_total_score ?? "--"}</strong>
                  </span>
                  {focusMode ? (
                    <span className="status-chip">
                      距初试 <strong>{days ?? "--"}</strong> 天
                    </span>
                  ) : null}
                </>
              ) : null}
              {focusMode ? (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={theme === "light" ? "切换到夜间模式" : "切换到日间模式"}
                  onClick={onToggleTheme}
                >
                  {theme === "light" ? <Moon size={14} /> : <Sun size={14} />}
                </button>
              ) : null}
              <button
                type="button"
                className="tutor-trigger"
                aria-pressed={tutorOpen}
                onClick={onToggleTutor}
              >
                <Sparkles size={15} />
                <span>AI 导师</span>
              </button>
            </div>
          </header>

          <main className="main-stage">{children}</main>
        </div>

        <TutorDrawer open={tutorOpen} onClose={onCloseTutor} prefill={tutorPrefill} />
      </div>
    </TutorLaunchContext.Provider>
  );
}
