import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Send, Sparkles, Square, X } from "lucide-react";
import { api, getActiveUserId, streamAgentTurn } from "../api";
import { useResource } from "../useResource";
import type { RoleOption, StreamEvent } from "../types";
import { ErrorNotice, FormulaBlock, Loading } from "./ui";
import type { TutorPrefill } from "./ui";

interface Turn {
  id: string;
  query: string;
  events: StreamEvent[];
  status: "streaming" | "done" | "error";
  error?: string;
}

interface AgentStatus {
  engine_label: string;
  roles: RoleOption[];
  blind_presets: { id: string; label: string; exclude_categories: string[] }[];
}

interface SessionItem {
  session_id: string;
  title: string;
  message_count: number;
}

const SUBJECT_OPTIONS = [
  { id: "math2", label: "数学二" },
  { id: "math1", label: "数学一" },
  { id: "math3", label: "数学三" },
  { id: "math396", label: "396 经济类联考" },
  { id: "math199", label: "199 管理类联考" },
  { id: "eng2", label: "英语二" },
  { id: "eng1", label: "英语一" },
  { id: "politics", label: "政治" },
  { id: "major_408", label: "专业课 408" },
  { id: "major_312", label: "专业课 312" },
  { id: "major_333", label: "专业课 333" },
  { id: "major_custom", label: "专业课自命题" },
  { id: "macro_policy", label: "择校与宏观政策" },
  { id: "reexam_adjust", label: "复试与调剂" },
];

const SLOT1_KEY_LABELS: Record<string, string> = {
  product: "产品",
  role: "角色",
  subject_domain: "学科领域",
  exam_cycle: "考季",
  identity: "考生身份",
  blind_policy: "盲测策略",
  anti_hallucination_rules: "溯源红线",
  advisory_thresholds: "建议阈值",
  target_schools: "目标院校",
  active_stage_plan: "当前阶段",
  personal_teaching_rules: "个人教学规则",
};

const CATEGORY_LABELS: Record<string, string> = {
  rules: "考纲铁律与策略",
  memory: "病灶教训与助记",
  syllabus: "考纲知识与理论卡",
  exams: "真题案例与母题解",
  templates: "变式骨架与模板",
  references: "底本索引与考情源",
};

export default function TutorDrawer({
  open,
  onClose,
  prefill,
}: {
  open: boolean;
  onClose: () => void;
  prefill?: TutorPrefill | null;
}) {
  const { data: status, error: statusError, reload: reloadStatus } = useResource<AgentStatus>(
    () => api.get("/api/agent/status"),
    [],
  );
  const [role, setRole] = useState("math_tutor");
  const [subject, setSubject] = useState("math2");
  const [preset, setPreset] = useState("normal_study");
  const [query, setQuery] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [chipNotice, setChipNotice] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const activeUserRef = useRef<string>(getActiveUserId());

  const loadSessions = async () => {
    try {
      const res = await api.get<{ sessions?: SessionItem[] }>("/api/agent/sessions");
      setSessions(res.sessions ?? []);
    } catch {
      /* 忽略会话列表加载失败，不阻断聊天 */
    }
  };

  useEffect(() => {
    if (!open) return;
    const currentUser = getActiveUserId();
    if (currentUser !== activeUserRef.current) {
      activeUserRef.current = currentUser;
      setSessionId(null);
      setTurns([]);
    }
    void loadSessions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns]);

  useEffect(() => {
    if (!prefill) return;
    if (prefill.role) setRole(prefill.role);
    if (prefill.domain) setSubject(prefill.domain);
    if (prefill.blindPreset) setPreset(prefill.blindPreset);
    if (prefill.prompt !== undefined) setQuery(prefill.prompt);
    // 仅在外部推送新的预填上下文时同步
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefill?.nonce]);

  useEffect(() => {
    if (open && prefill) inputRef.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, prefill?.nonce]);

  if (!open) return null;

  const roles = status?.roles && status.roles.length > 0 ? status.roles : [
    { id: "math_tutor", label: "数学导师" },
    { id: "planner", label: "规划师" },
    { id: "english_coach", label: "英语教练" },
  ];
  const presets = status?.blind_presets && status.blind_presets.length > 0 ? status.blind_presets : [
    { id: "normal_study", label: "日常答疑", exclude_categories: [] },
  ];

  const runTurn = async (text: string, action?: string) => {
    if (!text.trim() || streaming) return;
    const id = `turn_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    const newTurn: Turn = { id, query: text.trim(), events: [], status: "streaming" };
    setTurns((prev) => [...prev, newTurn]);
    setStreaming(true);
    setQuery("");
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamAgentTurn(
        {
          user_id: getActiveUserId(),
          role,
          subject_domain: subject,
          query: text.trim(),
          blind_preset: preset,
          action: action ?? null,
          session_id: sessionId,
        },
        (ev) => {
          if (ev.type === "meta" && ev.data?.session_id) {
            setSessionId(String(ev.data.session_id));
          }
          setTurns((prev) =>
            prev.map((t) => {
              if (t.id !== id) return t;
              const nextStatus =
                ev.type === "error" || (ev.type === "done" && ev.data?.status === "error")
                  ? "error"
                  : ev.type === "done"
                    ? "done"
                    : t.status;
              return { ...t, events: [...t.events, ev], status: nextStatus };
            }),
          );
        },
        controller.signal,
      );
      setTurns((prev) =>
        prev.map((t) => (t.id === id && t.status === "streaming" ? { ...t, status: "done" } : t)),
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "AI 导师暂时无法回应，请稍后再试。";
      setTurns((prev) =>
        prev.map((t) =>
          t.id === id
            ? { ...t, status: "error", error: msg, events: [...t.events, { type: "error", data: { message: msg } }] }
            : t,
        ),
      );
    } finally {
      setStreaming(false);
      abortRef.current = null;
      void loadSessions();
    }
  };

  const stop = () => {
    abortRef.current?.abort();
    setStreaming(false);
  };

  const startNewSession = () => {
    setSessionId(null);
    setTurns([]);
  };

  const parseRestoredEvents = (content: string): StreamEvent[] => {
    const out: StreamEvent[] = [];
    const mathRe = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g;
    let last = 0;
    let m: RegExpExecArray | null;
    while ((m = mathRe.exec(content)) !== null) {
      const text = content.slice(last, m.index).trim();
      if (text) out.push({ type: "text_delta", data: { text } });
      const latex = (m[1] ?? m[2] ?? "").trim();
      if (latex) out.push({ type: "latex_block", data: { latex } });
      last = m.index + m[0].length;
    }
    const tail = content.slice(last).trim();
    if (tail) out.push({ type: "text_delta", data: { text: tail } });
    out.push({ type: "done", data: { status: "ok" } });
    return out;
  };

  const switchSession = async (sid: string) => {
    if (!sid) {
      startNewSession();
      return;
    }
    if (streaming) return;
    setSessionId(sid);
    try {
      const data = await api.get<{ messages?: { sender: string; content: string }[] }>(
        `/api/agent/sessions/${encodeURIComponent(sid)}/messages`,
      );
      const restored: Turn[] = [];
      let current: Turn | null = null;
      const stamp = Date.now();
      for (const m of data.messages ?? []) {
        if (m.sender === "user") {
          current = {
            id: `hist_${stamp}_${restored.length}`,
            query: m.content,
            events: [],
            status: "done",
          };
          restored.push(current);
        } else if (m.sender === "assistant") {
          if (!current) {
            current = {
              id: `hist_${stamp}_${restored.length}`,
              query: "",
              events: [],
              status: "done",
            };
            restored.push(current);
          }
          current.events = [...current.events, ...parseRestoredEvents(m.content)];
          current = null;
        }
      }
      setTurns(restored);
    } catch {
      setChipNotice("历史记录读取失败");
    }
  };

  const deleteSession = async () => {
    if (!sessionId || streaming) return;
    const sid = sessionId;
    try {
      const res = await fetch(`/api/agent/sessions/${encodeURIComponent(sid)}`, {
        method: "DELETE",
        headers: { "X-Kaoyan-User": getActiveUserId(), Accept: "application/json" },
      });
      if (!res.ok) {
        setChipNotice("删除会话失败");
        return;
      }
      setSessions((prev) => prev.filter((s) => s.session_id !== sid));
      setSessionId(null);
      setTurns([]);
    } catch {
      setChipNotice("删除会话失败");
    }
  };

  const handleSubmit = () => {
    const text = query.trim();
    if (!text || streaming) return;
    void runTurn(text);
  };

  const renderEvents = (turn: Turn): ReactNode[] => {
    const nodes: ReactNode[] = [];
    let buffer = "";
    let key = 0;
    const flush = () => {
      if (buffer) {
        nodes.push(
          <div className="tutor-bubble" key={`text-${key++}`}>
            {buffer}
          </div>,
        );
        buffer = "";
      }
    };

    for (const ev of turn.events) {
      if (ev.type === "text_delta") {
        buffer += String(ev.data?.text ?? "");
        continue;
      }
      flush();
      if (ev.type === "meta") {
        const summary = ev.data?.slots_summary ?? {};
        const slot1Keys: string[] = (summary.slot1_keys ?? []).map(
          (k: string) => SLOT1_KEY_LABELS[k] ?? k,
        );
        const excluded: string[] = (summary.excluded_categories ?? []).map(
          (c: string) => CATEGORY_LABELS[c] ?? c,
        );
        nodes.push(
          <details className="slot-details" key={`meta-${key++}`}>
            <summary>
              {ev.data?.role_label ?? ev.data?.role} · 知识卡 {summary.slot2_card_count ?? 0} · 盲区{" "}
              {summary.slot3_open_gap_count ?? 0}
              {excluded.length ? "（已开启屏蔽）" : ""}
            </summary>
            <div className="slot-summary-grid">
              <div className="slot-summary-cell">
                <strong>硬约束与溯源</strong>
                <span>{slot1Keys.length ? slot1Keys.slice(0, 4).join("、") : "默认约束"}</span>
                {excluded.length ? <div>屏蔽：{excluded.join("、")}</div> : null}
              </div>
              <div className="slot-summary-cell">
                <strong>目标知识</strong>
                <span>已选入 {summary.slot2_card_count ?? 0} 张卡片</span>
              </div>
              <div className="slot-summary-cell">
                <strong>学习画像</strong>
                <span>关联 {summary.slot3_open_gap_count ?? 0} 个未销盲区</span>
              </div>
              <div className="slot-summary-cell">
                <strong>可下钻目录</strong>
                <span>{summary.slot4_entry_count ?? 0} 个关联条目</span>
              </div>
            </div>
          </details>,
        );
      } else if (ev.type === "latex_block") {
        nodes.push(<FormulaBlock latex={String(ev.data?.latex ?? "")} key={`latex-${key++}`} />);
      } else if (ev.type === "artifact") {
        const payload = ev.data?.payload ?? {};
        nodes.push(
          <div className="artifact-box" key={`art-${key++}`}>
            <strong>{ev.data?.title ?? "结构化产出"}</strong>
            {payload.question ? <div>{payload.question}</div> : null}
            {payload.answer ? (
              <details className="slot-details">
                <summary>参考要点</summary>
                <div className="slot-details-body">{payload.answer}</div>
              </details>
            ) : null}
          </div>,
        );
      } else if (ev.type === "action_chips") {
        const chips: { id: string; label: string; action?: string; payload?: Record<string, any> }[] =
          ev.data?.chips ?? [];
        const runChip = async (chip: { label: string; action?: string; payload?: Record<string, any> }) => {
          if (chip.action === "continue_prompt" && chip.payload?.prompt) {
            void runTurn(String(chip.payload.prompt), chip.action);
            return;
          }
          if (chip.action) {
            try {
              const res = await api.post<{ message?: string }>("/api/agent/action", {
                action: chip.action,
                domain: subject,
                title: chip.payload?.title ?? "",
                ...(chip.payload ?? {}),
              });
              setChipNotice(res.message || `已执行：${chip.label}`);
              return;
            } catch (err: any) {
              setChipNotice(err?.message || "执行失败");
              return;
            }
          }
          void runTurn(`${chip.label}：围绕刚才的问题继续`, chip.action);
        };
        nodes.push(
          <div className="chips" key={`chips-${key++}`}>
            {chips.map((chip) => (
              <button
                key={chip.id}
                type="button"
                className="chip-button"
                disabled={streaming}
                onClick={() => void runChip(chip)}
              >
                {chip.label}
              </button>
            ))}
          </div>,
        );
      } else if (ev.type === "writeback_proposal") {
        const items: { title?: string; target_status?: string; payload?: Record<string, any> }[] =
          ev.data?.items ?? [];
        const acceptItem = async (item: { title?: string; payload?: Record<string, any> }) => {
          try {
            const res = await api.post<{ message?: string }>("/api/agent/action", {
              action: "accept_proposal",
              domain: subject,
              title: item.title ?? "待验证经验",
              fix: item.payload?.goal ?? item.payload?.missing_mechanism ?? "",
            });
            setChipNotice(res.message || "已采纳写入个人库");
          } catch (err: any) {
            setChipNotice(err?.message || "采纳失败");
          }
        };
        nodes.push(
          <div className="proposal-box" key={`proposal-${key++}`}>
            <strong>候选沉淀</strong>
            {items.length ? (
              items.map((item, idx) => (
                <div key={idx} className="row-between tiny muted" style={{ marginTop: 4 }}>
                  <span>
                    {item.title ?? "待验证经验"}
                    <span className="tag" style={{ marginLeft: 6 }}>
                      {item.target_status === "candidate" ? "候选" : "待验证"}
                    </span>
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void acceptItem(item)}
                  >
                    采纳
                  </button>
                </div>
              ))
            ) : (
              <div className="tiny muted">本回合没有新增候选</div>
            )}
          </div>,
        );
      } else if (ev.type === "error") {
        nodes.push(
          <div className="notice error" key={`err-${key++}`} role="alert">
            <span>{ev.data?.message ?? "AI 导师暂时无法回应"}</span>
          </div>,
        );
      }
    }
    flush();
    return nodes;
  };

  return (
    <aside className="tutor-drawer" aria-label="AI 导师">
      <div className="drawer-head">
        <div className="row">
          <Sparkles size={18} color="var(--primary)" />
          <h2>AI 导师</h2>
        </div>
        <button type="button" className="dialog-close" aria-label="收起 AI 导师" onClick={onClose}>
          <X size={16} />
        </button>
      </div>

      <div className="drawer-controls">
        <div className="span-2 row">
          <select
            className="select"
            style={{ flex: 1, minWidth: 0 }}
            value={sessionId ?? ""}
            onChange={(e) => void switchSession(e.target.value)}
            disabled={streaming}
            aria-label="历史会话"
          >
            <option value="">新对话</option>
            {sessionId && !sessions.some((s) => s.session_id === sessionId) ? (
              <option value={sessionId}>当前对话</option>
            ) : null}
            {sessions.map((s) => (
              <option key={s.session_id} value={s.session_id}>
                {s.title || "未命名对话"}（{s.message_count}）
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-sm" onClick={startNewSession} disabled={streaming}>
            新对话
          </button>
          {sessionId ? (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => void deleteSession()}
              disabled={streaming}
            >
              删除
            </button>
          ) : null}
        </div>
        <label className="field">
          <span>辅导角色</span>
          <select className="select" value={role} onChange={(e) => setRole(e.target.value)}>
            {roles.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>学科</span>
          <select className="select" value={subject} onChange={(e) => setSubject(e.target.value)}>
            {SUBJECT_OPTIONS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field span-2">
          <span>对话模式</span>
          <select className="select" value={preset} onChange={(e) => setPreset(e.target.value)}>
            {presets.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        {statusError ? (
          <div className="span-2">
            <ErrorNotice message={statusError} onRetry={reloadStatus} />
          </div>
        ) : null}
      </div>

      <div className="drawer-scroll" ref={scrollRef}>
        {chipNotice ? (
          <div className="notice success" role="status" style={{ marginBottom: 8 }}>
            <span>{chipNotice}</span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setChipNotice("")}>
              关闭
            </button>
          </div>
        ) : null}
        {turns.length === 0 ? (
          <div className="empty">
            选好角色与学科，描述你卡住的题目或复习问题，导师会结合当前情境给出分步提示。
          </div>
        ) : (
          turns.map((turn) => (
            <div className="stack-sm" key={turn.id}>
              <div className="tutor-bubble user">{turn.query}</div>
              {turn.status === "streaming" && turn.events.length === 0 ? (
                <Loading label="正在整理上下文…" />
              ) : null}
              {renderEvents(turn)}
              {turn.status === "streaming" && turn.events.length > 0 ? (
                <div className="tiny muted">正在继续输出…</div>
              ) : null}
            </div>
          ))
        )}
      </div>

      <div className="drawer-composer">
        <textarea
          ref={inputRef}
          className="textarea"
          rows={3}
          placeholder="写下你的问题，例如：二重积分极坐标怎么定限"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
              e.preventDefault();
              handleSubmit();
            }
          }}
          aria-label="向 AI 导师提问"
        />
        <div className="row-between">
          <span className="tiny muted">{status?.engine_label ?? "正在读取运行状态…"}</span>
          <div className="row">
            {streaming ? (
              <button type="button" className="btn btn-sm" onClick={stop}>
                <Square size={13} />
                停止
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleSubmit}
              disabled={streaming || !query.trim()}
            >
              <Send size={14} />
              发送
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
