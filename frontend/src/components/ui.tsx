import { createContext, useContext, useEffect, useId, useRef } from "react";
import type { ReactNode } from "react";
import { RotateCw, Sparkles } from "lucide-react";

export interface TabItem {
  id: string;
  label: string;
}

function sanitizeDomId(raw: string): string {
  return raw.replace(/[^a-zA-Z0-9_-]/g, "");
}

function useTabPrefix(idPrefix?: string, fallback = "tabs"): string {
  const uid = sanitizeDomId(useId());
  return idPrefix ?? `${fallback}-${uid || "auto"}`;
}

export function SegmentedControl({
  options,
  value,
  onChange,
  label,
}: {
  options: TabItem[];
  value: string;
  onChange: (id: string) => void;
  label: string;
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((opt) => (
        <button
          key={opt.id}
          type="button"
          className="seg-btn"
          aria-pressed={value === opt.id}
          onClick={() => onChange(opt.id)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

export function StrikeDots({
  passed,
  total = 3,
  label = "进度",
}: {
  passed: number;
  total?: number;
  label?: string;
}) {
  const clamped = Math.max(0, Math.min(total, passed));
  return (
    <span className="strike-dots" aria-label={`${label} ${clamped}/${total}`}>
      <span>{label}</span>
      {Array.from({ length: total }).map((_, idx) => (
        <span
          key={idx}
          className={`strike-dot${idx < clamped ? " filled" : ""}`}
          aria-hidden="true"
        />
      ))}
      <span className="num">
        {clamped}/{total}
      </span>
    </span>
  );
}

export function Tabs({
  tabs,
  value,
  onChange,
  label,
  idPrefix,
}: {
  tabs: TabItem[];
  value: string;
  onChange: (id: string) => void;
  label: string;
  idPrefix?: string;
}) {
  const prefix = useTabPrefix(idPrefix);
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          id={`${prefix}-tab-${tab.id}`}
          aria-selected={value === tab.id}
          aria-controls={`${prefix}-panel-${tab.id}`}
          className="tab"
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}

export function TabPanel({
  id,
  active,
  children,
  idPrefix,
}: {
  id: string;
  active: boolean;
  children: ReactNode;
  idPrefix?: string;
}) {
  const prefix = useTabPrefix(idPrefix);
  if (!active) return null;
  return (
    <div
      role="tabpanel"
      id={`${prefix}-panel-${id}`}
      aria-labelledby={`${prefix}-tab-${id}`}
      tabIndex={0}
    >
      {children}
    </div>
  );
}

export interface TutorPrefill {
  role?: string;
  domain?: string;
  blindPreset?: string;
  prompt?: string;
  nonce?: number;
}

export interface TutorLauncher {
  openTutor: (prefill?: TutorPrefill) => void;
}

export const TutorLaunchContext = createContext<TutorLauncher>({ openTutor: () => {} });

export function useTutorLauncher(): TutorLauncher {
  return useContext(TutorLaunchContext);
}

export function FrameSection({
  title,
  actions,
  children,
  className,
  id,
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  id?: string;
}) {
  return (
    <section className={className ? `card ${className}` : "card"} id={id}>
      {title || actions ? (
        <div className="card-head">
          {title ? <div className="card-title">{title}</div> : <span />}
          {actions ? <div className="actions-row">{actions}</div> : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function TutorActionButton({
  role = "math_tutor",
  domain = "math2",
  blind_preset = "normal_study",
  prompt = "",
  children,
  label,
  variant = "default",
  title,
}: {
  role?: string;
  domain?: string;
  blind_preset?: string;
  prompt?: string;
  children?: ReactNode;
  label?: string;
  variant?: "default" | "primary" | "ghost";
  title?: string;
}) {
  const { openTutor } = useTutorLauncher();
  const variantClass =
    variant === "primary" ? " btn-primary" : variant === "ghost" ? " btn-ghost" : "";
  return (
    <button
      type="button"
      className={`btn btn-sm${variantClass}`}
      title={title}
      onClick={() => openTutor({ role, domain, blindPreset: blind_preset, prompt })}
    >
      <Sparkles size={13} />
      {children ?? label ?? "问 AI 导师"}
    </button>
  );
}

export function ModalDialog({
  open,
  onClose,
  title,
  children,
  actions,
  size,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  actions?: ReactNode;
  size?: "lg";
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!open || !dialog) return;
    if (!dialog.open) dialog.showModal();
    return () => {
      if (dialog.open) dialog.close();
    };
  }, [open]);

  if (!open) return null;

  return (
    <dialog
      ref={ref}
      className="modal"
      data-size={size}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClose={onClose}
    >
      <div className="dialog-head">
        <h2>{title}</h2>
        <button type="button" className="dialog-close" aria-label="关闭弹窗" onClick={onClose}>
          ✕
        </button>
      </div>
      <div className="dialog-body">{children}</div>
      {actions ? <div className="dialog-actions">{actions}</div> : null}
    </dialog>
  );
}

export function Disclosure({
  summary,
  children,
  open,
}: {
  summary: string;
  children: ReactNode;
  open?: boolean;
}) {
  return (
    <details className="disclosure" open={open}>
      <summary>{summary}</summary>
      <div className="disclosure-body">{children}</div>
    </details>
  );
}

export function Loading({ label = "正在加载…" }: { label?: string }) {
  return <div className="loading">{label}</div>;
}

export function ErrorNotice({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="notice error" role="alert">
      <span>{message}</span>
      {onRetry ? (
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          <RotateCw size={13} />
          重试
        </button>
      ) : null}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Metric({
  label,
  value,
  note,
  accent,
}: {
  label: string;
  value: ReactNode;
  note?: string;
  accent?: boolean;
}) {
  return (
    <div className={`metric-card${accent ? " is-accent" : ""}`}>
      <div className="metric-label">{label}</div>
      <div className={`metric-value num${accent ? " accent" : ""}`}>{value}</div>
      {note ? <div className="metric-note">{note}</div> : null}
    </div>
  );
}

export function Pill({
  tone,
  children,
}: {
  tone?: "success" | "warning" | "danger" | "primary";
  children: ReactNode;
}) {
  return <span className={`pill${tone ? ` ${tone}` : ""}`}>{children}</span>;
}

export function Bar({
  label,
  value,
  max = 100,
  tone,
}: {
  label: string;
  value: number;
  max?: number;
  tone?: "success" | "warning" | "danger";
}) {
  const ratio = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
  return (
    <div className="bar-row">
      <span>{label}</span>
      <div className="bar-track" role="presentation">
        <div className={`bar-fill${tone ? ` ${tone}` : ""}`} style={{ width: `${ratio * 100}%` }} />
      </div>
      <span className="bar-value">
        {Math.round(value)}/{max}
      </span>
    </div>
  );
}

export function formatLatex(raw: string): string {
  let s = raw || "";
  const frac = /\\frac\{([^{}]+)\}\{([^{}]+)\}/g;
  for (let i = 0; i < 4 && frac.test(s); i += 1) {
    s = s.replace(frac, "($1)/($2)");
  }
  const under = /\\underbrace\{([^{}]*)\}_\{([^{}]*)\}/g;
  for (let i = 0; i < 4 && under.test(s); i += 1) {
    s = s.replace(under, "$1（$2）");
  }
  s = s
    .replace(/\\text\{([^{}]*)\}/g, "$1")
    .replace(/\\lim_\{([^{}]*)\}/g, "lim[$1]")
    .replace(/\\lim/g, "lim")
    .replace(/\\to/g, "→")
    .replace(/\\rightarrow/g, "→")
    .replace(/\\int/g, "∫")
    .replace(/\\sum/g, "∑")
    .replace(/\\Delta/g, "Δ")
    .replace(/\\pi/g, "π")
    .replace(/\\infty/g, "∞")
    .replace(/\\le/g, "≤")
    .replace(/\\ge/g, "≥")
    .replace(/\\neq/g, "≠")
    .replace(/\\in\b/g, "∈")
    .replace(/\\times/g, "×")
    .replace(/\\cdot/g, "·")
    .replace(/\\sin/g, "sin")
    .replace(/\\cos/g, "cos")
    .replace(/\\ln/g, "ln")
    .replace(/\\quad/g, "  ")
    .replace(/\\[,;:]/g, " ")
    .replace(/\\\{/g, "{")
    .replace(/\\\}/g, "}")
    .replace(/\^\{([^{}]*)\}/g, "^($1)")
    .replace(/_\{([^{}]*)\}/g, "_($1)");
  return s;
}

export function FormulaBlock({ latex }: { latex: string }) {
  return (
    <div className="latex-block" role="math" aria-label="公式">
      {formatLatex(latex)}
    </div>
  );
}

export function OfflineHint({ message }: { message: string }) {
  return (
    <div className="notice warning" role="status">
      <span>{message}</span>
    </div>
  );
}
