import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { RotateCcw, Search, Shuffle, Star, Upload } from "lucide-react";
import { api } from "../api";
import type {
  PoliticsBankPayload,
  PoliticsBankPrefs,
  PoliticsBankQuestion,
  PoliticsBankRecord,
  PoliticsBankRevealed,
  PoliticsBankWrongEntry,
} from "../types";
import { Empty, ErrorNotice, Loading, ModalDialog, TutorActionButton } from "./ui";

const LETTERS = "ABCDE";
const AUTO_NEXT_DELAY = 500;
const LEGACY_STORAGE_KEY = "politics517_quiz_v1";

const STATUS_LABELS: Record<PoliticsBankPrefs["status"], string> = {
  all: "全部",
  unanswered: "未做",
  wrong: "错题本",
  fav: "收藏",
};

const pad2 = (n: number) => String(n).padStart(2, "0");
const pad3 = (n: number) => String(n).padStart(3, "0");

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable) {
    return true;
  }
  if (target.closest(".tutor-drawer, dialog, [role='dialog']")) {
    return true;
  }
  return false;
}

function buildTutorPrompt(
  q: PoliticsBankQuestion,
  selected: string,
  revealed?: PoliticsBankRevealed,
): string {
  const opts = (q.optionLabels?.length ? q.optionLabels : Object.keys(q.options))
    .map((k) => `${k}. ${q.options[k]}`)
    .join("\n");
  const kps = (q.knowledge ?? []).map((k) => `知识点 ${pad3(k.no)} ${k.title}`).join("；");
  const ans = revealed?.answer ? `正确答案：${revealed.answer}` : "";
  const mine = selected ? `我的作答：${selected}` : "";
  return [
    `请作为考研政治排雷官，按 A 类表述本身错误与 B 类表述正确但与题干无关两条轨道，逐项解析这道${q.type}题：`,
    `【原题号 ${pad3(q.id)} · ${q.subject} · 第${pad2(q.chapterNo)}章 ${q.chapter}】`,
    q.stem,
    opts,
    [mine, ans, kps ? `关联考点：${kps}` : ""].filter(Boolean).join(" | "),
  ].join("\n");
}

export interface Politics517JumpTarget {
  chapter?: "all" | number;
  questionId?: number;
  status?: PoliticsBankPrefs["status"];
  nonce: number;
}

export default function Politics517Bank({
  onMutate,
  jumpTarget,
  onOpenAnalytics,
}: {
  onMutate?: () => void;
  jumpTarget?: Politics517JumpTarget | null;
  onOpenAnalytics?: () => void;
}) {
  const searchInputId = useId();
  const chapterSelectId = useId();

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [bank, setBank] = useState<PoliticsBankPayload | null>(null);

  const [records, setRecords] = useState<Record<string, PoliticsBankRecord>>({});
  const [wrongBook, setWrongBook] = useState<Record<string, PoliticsBankWrongEntry>>({});
  const [favorites, setFavorites] = useState<Record<string, boolean>>({});
  const [revealed, setRevealed] = useState<Record<string, PoliticsBankRevealed>>({});
  const [prefs, setPrefs] = useState<PoliticsBankPrefs>({
    chapter: "all",
    type: "all",
    status: "all",
    wrongShowAll: false,
    autoNext: false,
    currentId: null,
  });

  const [searchText, setSearchText] = useState("");
  const [currentId, setCurrentId] = useState<number | null>(null);
  const [selectedLetters, setSelectedLetters] = useState<string[]>([]);
  const [wrongAttempts, setWrongAttempts] = useState<Record<string, PoliticsBankRecord>>({});
  const [sessionPinnedIds, setSessionPinnedIds] = useState<Record<string, boolean>>({});
  const [submitting, setSubmitting] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");

  const [resetOpen, setResetOpen] = useState(false);
  const [resetClearFavs, setResetClearFavs] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [importJsonText, setImportJsonText] = useState("");
  const [importBusy, setImportBusy] = useState(false);
  const [hasLegacyLocal, setHasLegacyLocal] = useState(false);

  const autoNextTimerRef = useRef<number | null>(null);
  const prefsTimerRef = useRef<number | null>(null);
  const cardRef = useRef<HTMLElement | null>(null);

  const isFinePointer = useMemo(
    () =>
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(pointer: fine)").matches,
    [],
  );

  const clearAutoNext = useCallback(() => {
    if (autoNextTimerRef.current !== null) {
      window.clearTimeout(autoNextTimerRef.current);
      autoNextTimerRef.current = null;
    }
  }, []);

  const hydrateFromPayload = useCallback((payload: PoliticsBankPayload) => {
    setBank(payload);
    setRecords(payload.state.records ?? {});
    setWrongBook(payload.state.wrongBook ?? {});
    setFavorites(payload.state.favorites ?? {});
    setRevealed(payload.revealed ?? {});
    setPrefs(payload.state.prefs);
    setCurrentId(payload.state.prefs.currentId ?? null);
  }, []);

  const loadBank = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.get<PoliticsBankPayload>("/api/politics/bank");
      hydrateFromPayload(data);
    } catch (e: any) {
      setError(e?.message || "题库加载失败");
    } finally {
      setLoading(false);
    }
  }, [hydrateFromPayload]);

  useEffect(() => {
    loadBank();
    try {
      setHasLegacyLocal(Boolean(window.localStorage.getItem(LEGACY_STORAGE_KEY)));
    } catch {
      setHasLegacyLocal(false);
    }
    return () => {
      clearAutoNext();
      if (prefsTimerRef.current !== null) window.clearTimeout(prefsTimerRef.current);
    };
  }, [loadBank, clearAutoNext]);

  useEffect(() => {
    if (!jumpTarget || !bank) return;
    clearAutoNext();
    setSearchText("");
    setWrongAttempts({});
    setSessionPinnedIds({});
    setPrefs((prev) => {
      const next: PoliticsBankPrefs = {
        ...prev,
        chapter: jumpTarget.chapter !== undefined ? jumpTarget.chapter : "all",
        type: "all",
        status: jumpTarget.status !== undefined ? jumpTarget.status : "all",
        wrongShowAll: jumpTarget.status === "wrong" ? false : prev.wrongShowAll,
        currentId: jumpTarget.questionId ?? prev.currentId,
      };
      persistPrefs(next);
      return next;
    });
    if (jumpTarget.questionId !== undefined) {
      setCurrentId(jumpTarget.questionId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jumpTarget?.nonce, Boolean(bank)]);

  const persistPrefs = useCallback((nextPrefs: PoliticsBankPrefs) => {
    if (prefsTimerRef.current !== null) window.clearTimeout(prefsTimerRef.current);
    prefsTimerRef.current = window.setTimeout(() => {
      api.patch("/api/politics/bank/prefs", { prefs: nextPrefs }).catch(() => {
        /* 偏好同步失败不打断做题 */
      });
    }, 280);
  }, []);

  const updatePrefs = useCallback(
    (patch: Partial<PoliticsBankPrefs>, resetWrongRound = false) => {
      clearAutoNext();
      if (resetWrongRound) setWrongAttempts({});
      if (
        patch.chapter !== undefined ||
        patch.type !== undefined ||
        patch.status !== undefined ||
        patch.wrongShowAll !== undefined
      ) {
        setSessionPinnedIds({});
      }
      setPrefs((prev) => {
        const next = { ...prev, ...patch };
        persistPrefs(next);
        return next;
      });
    },
    [clearAutoNext, persistPrefs],
  );

  const questions = bank?.questions ?? [];
  const chapters = bank?.chapters ?? [];

  const byId = useMemo(() => {
    const m = new Map<number, PoliticsBankQuestion>();
    for (const q of questions) m.set(q.id, q);
    return m;
  }, [questions]);

  const chapterById = useMemo(() => {
    const m = new Map<number, (typeof chapters)[number]>();
    for (const c of chapters) m.set(c.no, c);
    return m;
  }, [chapters]);

  const subjectOrder = useMemo(() => {
    const out: string[] = [];
    for (const c of chapters) {
      if (!out.includes(c.subject)) out.push(c.subject);
    }
    return out;
  }, [chapters]);

  const searchIndex = useMemo(() => {
    const map = new Map<number, string>();
    for (const q of questions) {
      const kpText = (q.knowledge ?? [])
        .map((k) => `知识点 ${pad3(k.no)} ${k.title}`)
        .join(" ");
      const hay = [
        String(q.id),
        pad3(q.id),
        q.type,
        q.subject,
        q.chapter,
        String(q.chapterNo),
        q.stem,
        ...Object.values(q.options),
        kpText,
        q.kpDirection ?? "",
        q.kpPrefix ?? "",
        q.source ?? "",
      ]
        .join(" ")
        .toLowerCase();
      map.set(q.id, hay);
    }
    return map;
  }, [questions]);

  const isWrongMode = prefs.status === "wrong";

  const displayRecord = useCallback(
    (id: number): PoliticsBankRecord | undefined => {
      const key = String(id);
      return isWrongMode ? wrongAttempts[key] : records[key];
    },
    [isWrongMode, wrongAttempts, records],
  );

  const session = useMemo(() => {
    const query = searchText.trim().toLowerCase();
    return questions
      .filter((q) => {
        if (prefs.chapter !== "all" && q.chapterNo !== prefs.chapter) return false;
        if (prefs.type !== "all" && q.type !== prefs.type) return false;
        const key = String(q.id);
        const pinned = Boolean(sessionPinnedIds[key]);
        if (prefs.status === "unanswered" && records[key] && !pinned) return false;
        if (prefs.status === "wrong") {
          const entry = wrongBook[key];
          if (!entry) return false;
          if (!prefs.wrongShowAll && entry.mastered && !wrongAttempts[key] && !pinned) return false;
        }
        if (prefs.status === "fav" && !favorites[key]) return false;
        if (query && !(searchIndex.get(q.id) ?? "").includes(query)) return false;
        return true;
      })
      .map((q) => q.id);
  }, [questions, prefs, records, wrongBook, wrongAttempts, sessionPinnedIds, favorites, searchText, searchIndex]);

  // 保证 currentId 始终落在当前筛选范围内
  useEffect(() => {
    if (!session.length) {
      if (currentId !== null) setCurrentId(null);
      return;
    }
    if (currentId === null || !session.includes(currentId)) {
      const nextId = session[0];
      setCurrentId(nextId);
      setPrefs((prev) => {
        if (prev.currentId === nextId) return prev;
        const next = { ...prev, currentId: nextId };
        persistPrefs(next);
        return next;
      });
    }
  }, [session, currentId, persistPrefs]);

  // 切换题目或模式时同步已选状态
  const activeRecord = currentId !== null ? displayRecord(currentId) : undefined;
  const activeSubmitted = Boolean(activeRecord);

  useEffect(() => {
    if (currentId === null) {
      setSelectedLetters([]);
      return;
    }
    if (activeRecord) {
      setSelectedLetters(activeRecord.selected.split(""));
    } else {
      setSelectedLetters([]);
    }
  }, [currentId, activeRecord]);

  const stats = useMemo(() => {
    const recVals = Object.values(records);
    const done = recVals.length;
    const correct = recVals.filter((r) => r.correct).length;
    const wrongEntries = Object.values(wrongBook);
    const wrongUnmastered = wrongEntries.filter((w) => !w.mastered).length;
    return {
      total: questions.length,
      done,
      accuracy: done ? Math.round((correct / done) * 100) : 0,
      wrongUnmastered,
      wrongTotal: wrongEntries.length,
      favorites: Object.keys(favorites).length,
    };
  }, [records, wrongBook, favorites, questions.length]);

  const doneByChapter = useMemo(() => {
    const map: Record<number, number> = {};
    for (const k of Object.keys(records)) {
      const q = byId.get(Number(k));
      if (!q) continue;
      map[q.chapterNo] = (map[q.chapterNo] || 0) + 1;
    }
    return map;
  }, [records, byId]);

  const currentQuestion = currentId !== null ? byId.get(currentId) ?? null : null;
  const currentIndex = currentId !== null ? session.indexOf(currentId) : -1;
  const currentRevealed = currentId !== null ? revealed[String(currentId)] : undefined;

  const goTo = useCallback(
    (id: number, scrollToCard = false) => {
      if (!session.includes(id)) return;
      clearAutoNext();
      setCurrentId(id);
      setPrefs((prev) => {
        const next = { ...prev, currentId: id };
        persistPrefs(next);
        return next;
      });
      if (scrollToCard) {
        window.requestAnimationFrame(() => {
          cardRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        });
      }
    },
    [session, clearAutoNext, persistPrefs],
  );

  const prevQuestion = useCallback(() => {
    if (currentIndex > 0) goTo(session[currentIndex - 1]);
  }, [currentIndex, session, goTo]);

  const nextQuestion = useCallback(() => {
    if (currentIndex >= 0 && currentIndex < session.length - 1) {
      goTo(session[currentIndex + 1]);
    }
  }, [currentIndex, session, goTo]);

  const randomQuestion = useCallback(() => {
    if (!session.length) return;
    const pool = session.length > 1 ? session.filter((id) => id !== currentId) : session;
    const pick = pool[Math.floor(Math.random() * pool.length)];
    goTo(pick, true);
  }, [session, currentId, goTo]);

  const selectLetter = useCallback(
    (letter: string) => {
      if (!currentQuestion || activeSubmitted || !currentQuestion.options[letter]) return;
      if (currentQuestion.type === "单选") {
        setSelectedLetters([letter]);
      } else {
        setSelectedLetters((prev) =>
          prev.includes(letter) ? prev.filter((x) => x !== letter) : [...prev, letter].sort(),
        );
      }
    },
    [currentQuestion, activeSubmitted],
  );

  const submitCurrent = useCallback(async () => {
    if (!currentQuestion || activeSubmitted || !selectedLetters.length || submitting) return;
    setSubmitting(true);
    try {
      const res = await api.post<any>("/api/politics/bank/submit", {
        id: currentQuestion.id,
        selected: selectedLetters,
        sync_global_error: true,
      });
      const key = String(currentQuestion.id);
      const rec: PoliticsBankRecord = res.record;
      setSessionPinnedIds((prev) => ({ ...prev, [key]: true }));
      setRecords((prev) => ({ ...prev, [key]: rec }));
      setRevealed((prev) => ({
        ...prev,
        [key]: {
          answer: res.answer,
          explanation: res.explanation ?? [],
          explanationTags: res.explanationTags ?? [],
        },
      }));
      if (res.wrongEntry) {
        setWrongBook((prev) => ({ ...prev, [key]: res.wrongEntry }));
      }
      if (isWrongMode) {
        setWrongAttempts((prev) => ({ ...prev, [key]: rec }));
      }

      const hasNext = currentIndex >= 0 && currentIndex < session.length - 1;
      setStatusMsg(
        res.correct
          ? hasNext
            ? "回答正确"
            : "回答正确，本范围已完成"
          : `回答错误，正确答案 ${res.answer}（已记入错题本）`,
      );
      onMutate?.();

      if (prefs.autoNext && hasNext) {
        clearAutoNext();
        const targetNext = session[currentIndex + 1];
        autoNextTimerRef.current = window.setTimeout(() => {
          autoNextTimerRef.current = null;
          goTo(targetNext);
        }, AUTO_NEXT_DELAY);
      }
    } catch (e: any) {
      setStatusMsg(e?.message || "提交判题失败");
    } finally {
      setSubmitting(false);
    }
  }, [
    currentQuestion,
    activeSubmitted,
    selectedLetters,
    submitting,
    isWrongMode,
    currentIndex,
    session,
    prefs.autoNext,
    clearAutoNext,
    goTo,
    onMutate,
  ]);

  const redoCurrent = useCallback(async () => {
    if (!currentQuestion) return;
    clearAutoNext();
    const key = String(currentQuestion.id);
    try {
      await api.post("/api/politics/bank/redo", {
        id: currentQuestion.id,
        wrong_mode: isWrongMode,
      });
      if (isWrongMode) {
        setWrongAttempts((prev) => {
          const next = { ...prev };
          delete next[key];
          return next;
        });
      } else {
        setRecords((prev) => {
          const next = { ...prev };
          delete next[key];
          return next;
        });
      }
      setSelectedLetters([]);
      setStatusMsg("");
    } catch (e: any) {
      setStatusMsg(e?.message || "重做失败");
    }
  }, [currentQuestion, isWrongMode, clearAutoNext]);

  const toggleFavorite = useCallback(async () => {
    if (!currentQuestion) return;
    const key = String(currentQuestion.id);
    try {
      const res = await api.post<any>("/api/politics/bank/favorite", { id: currentQuestion.id });
      setFavorites((prev) => {
        const next = { ...prev };
        if (res.favorite) next[key] = true;
        else delete next[key];
        return next;
      });
    } catch (e: any) {
      setStatusMsg(e?.message || "收藏操作失败");
    }
  }, [currentQuestion]);

  const clearFilters = useCallback(() => {
    setSearchText("");
    updatePrefs({ chapter: "all", type: "all", status: "all", wrongShowAll: false }, true);
  }, [updatePrefs]);

  const openWrongBook = useCallback(() => {
    setSearchText("");
    updatePrefs({ chapter: "all", type: "all", status: "wrong", wrongShowAll: false }, true);
  }, [updatePrefs]);

  const confirmReset = useCallback(async () => {
    try {
      const res = await api.post<any>("/api/politics/bank/reset", {
        clear_favorites: resetClearFavs,
      });
      clearAutoNext();
      setRecords(res.state.records ?? {});
      setWrongBook(res.state.wrongBook ?? {});
      setFavorites(res.state.favorites ?? {});
      setRevealed({});
      setWrongAttempts({});
      setSessionPinnedIds({});
      setSelectedLetters([]);
      setResetOpen(false);
      setResetClearFavs(false);
      setStatusMsg(resetClearFavs ? "已清空全部做题记录、错题本与收藏" : "已清空做题记录与错题本（收藏已保留）");
      onMutate?.();
    } catch (e: any) {
      setStatusMsg(e?.message || "清空失败");
    }
  }, [resetClearFavs, clearAutoNext, onMutate]);

  const runLegacyImport = useCallback(
    async (rawObj: Record<string, any>) => {
      setImportBusy(true);
      try {
        const res = await api.post<PoliticsBankPayload & { import_summary?: any }>(
          "/api/politics/bank/import-legacy",
          { data: rawObj, sync_global_error: true },
        );
        hydrateFromPayload(res);
        setWrongAttempts({});
        setImportOpen(false);
        setImportJsonText("");
        const s = res.import_summary;
        setStatusMsg(
          s
            ? `已导入旧记录：做题 ${s.imported_records} 题、错题 ${s.imported_wrong} 题、收藏 ${s.imported_favorites} 题`
            : "旧记录已导入",
        );
        onMutate?.();
      } catch (e: any) {
        setStatusMsg(e?.message || "导入失败，请检查 JSON 格式");
      } finally {
        setImportBusy(false);
      }
    },
    [hydrateFromPayload, onMutate],
  );

  const handleImportFromBrowser = useCallback(() => {
    try {
      const raw = window.localStorage.getItem(LEGACY_STORAGE_KEY);
      if (!raw) {
        setStatusMsg("当前浏览器未检测到旧版刷题记录");
        return;
      }
      const parsed = JSON.parse(raw);
      runLegacyImport(parsed);
    } catch {
      setStatusMsg("读取本地旧记录失败");
    }
  }, [runLegacyImport]);

  const handleImportFromText = useCallback(() => {
    if (!importJsonText.trim()) {
      setStatusMsg("请先粘贴旧记录 JSON 内容");
      return;
    }
    try {
      const parsed = JSON.parse(importJsonText);
      runLegacyImport(parsed);
    } catch {
      setStatusMsg("JSON 格式无法解析，请检查后重试");
    }
  }, [importJsonText, runLegacyImport]);

  // 键盘快捷键：仅在当前刷题组件挂载、无弹窗且焦点不在输入框/导师抽屉时生效
  useEffect(() => {
    if (resetOpen || importOpen) return;

    const handleKeydown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      if (isTypingTarget(event.target)) return;

      if (event.key === "ArrowLeft") {
        if (currentId !== null) {
          event.preventDefault();
          prevQuestion();
        }
        return;
      }
      if (event.key === "ArrowRight") {
        if (currentId !== null) {
          event.preventDefault();
          nextQuestion();
        }
        return;
      }

      const targetEl = event.target instanceof HTMLElement ? event.target : null;
      const isInteractive = Boolean(
        targetEl?.closest("button, a, summary, input, select, textarea, [role='button']"),
      );

      if (event.key === "Enter") {
        if (isInteractive || !currentQuestion || activeSubmitted || !selectedLetters.length) return;
        event.preventDefault();
        submitCurrent();
        return;
      }

      if (event.key === " " || event.code === "Space") {
        if (isInteractive || event.repeat || !currentQuestion || !activeSubmitted) return;
        event.preventDefault();
        if (currentIndex >= 0 && currentIndex < session.length - 1) {
          nextQuestion();
        } else {
          setStatusMsg("本范围已完成");
        }
        return;
      }

      let letter: string | null = null;
      if (/^[a-eA-E]$/.test(event.key)) letter = event.key.toUpperCase();
      else if (/^[1-5]$/.test(event.key)) letter = LETTERS[Number(event.key) - 1];
      if (!letter || !currentQuestion || activeSubmitted) return;
      if (!currentQuestion.options[letter]) return;
      event.preventDefault();
      selectLetter(letter);
    };

    document.addEventListener("keydown", handleKeydown);
    return () => document.removeEventListener("keydown", handleKeydown);
  }, [
    resetOpen,
    importOpen,
    currentId,
    currentQuestion,
    activeSubmitted,
    selectedLetters.length,
    currentIndex,
    session.length,
    prevQuestion,
    nextQuestion,
    submitCurrent,
    selectLetter,
  ]);

  if (loading && !bank) return <Loading label="正在加载帽子题 500 题库…" />;
  if (error && !bank) return <ErrorNotice message={error} onRetry={loadBank} />;
  if (!bank) return <Empty>暂无政治题库数据。</Empty>;

  const doneInScope = session.filter((id) => Boolean(displayRecord(id))).length;
  const activeChapter = prefs.chapter === "all" ? null : chapterById.get(prefs.chapter) ?? null;
  const scopeTitle = activeChapter
    ? `第${pad2(activeChapter.no)}章 ${activeChapter.title}`
    : isWrongMode
      ? "错题本"
      : "全部题目";

  const scopeParts: string[] = [];
  if (prefs.type !== "all") scopeParts.push(prefs.type);
  if (prefs.status !== "all" && !(isWrongMode && !activeChapter)) {
    scopeParts.push(STATUS_LABELS[prefs.status]);
  }
  if (searchText.trim()) scopeParts.push(`搜索“${searchText.trim()}”`);
  scopeParts.push(`共 ${session.length} 题`);
  scopeParts.push(`${isWrongMode ? "本轮已做" : "已做"} ${doneInScope} 题`);

  const wrongEntriesCount = Object.keys(wrongBook).length;
  const allWrongMastered =
    wrongEntriesCount > 0 && Object.values(wrongBook).every((item) => item.mastered);

  const optionLetters = currentQuestion
    ? currentQuestion.optionLabels?.length
      ? currentQuestion.optionLabels
      : Object.keys(currentQuestion.options)
    : [];
  const answerSet = new Set((currentRevealed?.answer ?? "").split(""));
  const isFav = currentQuestion ? Boolean(favorites[String(currentQuestion.id)]) : false;
  const wrongEntry = currentQuestion ? wrongBook[String(currentQuestion.id)] : undefined;

  return (
    <div className="pol517-wrap stack">
      {/* 顶部真实动态统计条 */}
      <div className="pol517-stats" aria-label="刷题统计">
        <div className="pol517-stat">
          <span className="pol517-stat-label">已做</span>
          <span className="pol517-stat-val num">
            {stats.done}
            <small>/{stats.total}</small>
          </span>
        </div>
        <div className="pol517-stat">
          <span className="pol517-stat-label">正确率</span>
          <span className="pol517-stat-val num">{stats.accuracy}%</span>
        </div>
        <button
          type="button"
          className={`pol517-stat pol517-stat-btn${prefs.status === "wrong" ? " is-active" : ""}`}
          onClick={openWrongBook}
          aria-pressed={prefs.status === "wrong"}
        >
          <span className="pol517-stat-label">错题本</span>
          <span className="pol517-stat-val num">
            {stats.wrongUnmastered}
            {stats.wrongTotal > 0 ? <small>/{stats.wrongTotal}</small> : null}
          </span>
        </button>
        <button
          type="button"
          className={`pol517-stat pol517-stat-btn${prefs.status === "fav" ? " is-active" : ""}`}
          onClick={() => updatePrefs({ status: prefs.status === "fav" ? "all" : "fav" }, true)}
          aria-pressed={prefs.status === "fav"}
        >
          <span className="pol517-stat-label">收藏</span>
          <span className="pol517-stat-val num">{stats.favorites}</span>
        </button>
      </div>

      {statusMsg ? (
        <div className="notice" role="status" aria-live="polite">
          <span>{statusMsg}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setStatusMsg("")}>
            关闭
          </button>
        </div>
      ) : null}

      <div className="pol517-layout">
        {/* 左栏：15 章进度导航 */}
        <aside className="pol517-chapters card" aria-label="政治章节筛选">
          <div className="pol517-chapters-head">
            <h3>章节</h3>
            <button type="button" className="btn btn-ghost btn-sm" onClick={clearFilters}>
              清空筛选
            </button>
          </div>

          <div className="pol517-chapter-list">
            <button
              type="button"
              className={`pol517-chapter-btn${prefs.chapter === "all" ? " is-active" : ""}`}
              aria-pressed={prefs.chapter === "all"}
              onClick={() => updatePrefs({ chapter: "all" })}
            >
              <span className="pol517-chapter-top">
                <span className="pol517-chapter-name">全部题目</span>
                <span className="pol517-chapter-count num">
                  {stats.done}/{stats.total}
                </span>
              </span>
              <span className="pol517-chapter-bar" aria-hidden="true">
                <span style={{ width: `${stats.total ? (stats.done / stats.total) * 100 : 0}%` }} />
              </span>
            </button>

            {subjectOrder.map((subj) => (
              <div key={subj} className="pol517-chapter-group">
                <div className="pol517-group-title">{subj}</div>
                {chapters
                  .filter((c) => c.subject === subj)
                  .sort((a, b) => a.no - b.no)
                  .map((c) => {
                    const done = doneByChapter[c.no] || 0;
                    const active = prefs.chapter === c.no;
                    return (
                      <button
                        key={c.no}
                        type="button"
                        className={`pol517-chapter-btn${active ? " is-active" : ""}`}
                        aria-pressed={active}
                        onClick={() => updatePrefs({ chapter: c.no })}
                      >
                        <span className="pol517-chapter-top">
                          <span className="pol517-chapter-name">
                            {pad2(c.no)} {c.title}
                          </span>
                          <span className="pol517-chapter-count num">
                            {done}/{c.count}
                          </span>
                        </span>
                        <span className="pol517-chapter-bar" aria-hidden="true">
                          <span style={{ width: `${c.count ? (done / c.count) * 100 : 0}%` }} />
                        </span>
                      </button>
                    );
                  })}
              </div>
            ))}
          </div>

          <div className="pol517-chapters-foot">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setImportOpen(true)}
            >
              <Upload size={13} />
              导入旧记录
            </button>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => setResetOpen(true)}
            >
              <RotateCcw size={13} />
              清空记录
            </button>
          </div>
        </aside>

        {/* 右栏：筛选 + 答题卡 + 题目主卡 */}
        <div className="pol517-main stack">
          <div className="pol517-filter-bar card">
            <div className="pol517-filter-row">
              <span className="pol517-filter-label">题型</span>
              <div className="segmented" role="group" aria-label="题型筛选">
                {(["all", "单选", "多选"] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    className="seg-btn"
                    aria-pressed={prefs.type === t}
                    onClick={() => updatePrefs({ type: t })}
                  >
                    {t === "all" ? "全部" : t}
                  </button>
                ))}
              </div>
            </div>

            <div className="pol517-filter-row">
              <span className="pol517-filter-label">状态</span>
              <div className="segmented" role="group" aria-label="状态筛选">
                {(["all", "unanswered", "wrong", "fav"] as const).map((st) => (
                  <button
                    key={st}
                    type="button"
                    className="seg-btn"
                    aria-pressed={prefs.status === st}
                    onClick={() => updatePrefs({ status: st }, st === "wrong" || isWrongMode)}
                  >
                    {STATUS_LABELS[st]}
                  </button>
                ))}
              </div>
            </div>

            {isWrongMode ? (
              <label className="pol517-check-label">
                <input
                  type="checkbox"
                  checked={prefs.wrongShowAll}
                  onChange={(e) => updatePrefs({ wrongShowAll: e.target.checked })}
                />
                <span>包含已掌握</span>
              </label>
            ) : null}

            <div className="pol517-filter-row pol517-mobile-chapter">
              <label className="pol517-filter-label" htmlFor={chapterSelectId}>
                章节
              </label>
              <select
                id={chapterSelectId}
                className="select"
                value={String(prefs.chapter)}
                onChange={(e) => {
                  const v = e.target.value;
                  updatePrefs({ chapter: v === "all" ? "all" : Number(v) });
                }}
              >
                <option value="all">全部题目（{stats.total}题）</option>
                {subjectOrder.map((subj) => (
                  <optgroup key={subj} label={subj}>
                    {chapters
                      .filter((c) => c.subject === subj)
                      .sort((a, b) => a.no - b.no)
                      .map((c) => (
                        <option key={c.no} value={String(c.no)}>
                          {pad2(c.no)} {c.title}（{c.count}题）
                        </option>
                      ))}
                  </optgroup>
                ))}
              </select>
            </div>

            <div className="pol517-search">
              <label htmlFor={searchInputId} className="pol517-sr-only">
                搜索题目
              </label>
              <Search size={14} className="pol517-search-icon" aria-hidden="true" />
              <input
                id={searchInputId}
                type="search"
                className="input pol517-search-input"
                placeholder="搜索题干、知识点、来源或题号"
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                autoComplete="off"
              />
            </div>

            <div className="pol517-mobile-actions">
              <button type="button" className="btn btn-sm btn-ghost" onClick={clearFilters}>
                清空筛选
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setImportOpen(true)}>
                <Upload size={13} />
                导入
              </button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setResetOpen(true)}>
                <RotateCcw size={13} />
                清空
              </button>
            </div>
          </div>

          <div className="pol517-scope card">
            <div className="pol517-scope-info">
              <strong className="pol517-scope-title">{scopeTitle}</strong>
              <span className="small muted num">{scopeParts.join(" · ")}</span>
            </div>
            <div className="pol517-scope-track" aria-hidden="true">
              <span
                style={{
                  width: `${session.length ? (doneInScope / session.length) * 100 : 0}%`,
                }}
              />
            </div>
            <div className="pol517-scope-actions">
              <label className="pol517-check-label">
                <input
                  type="checkbox"
                  checked={prefs.autoNext}
                  onChange={(e) => updatePrefs({ autoNext: e.target.checked })}
                />
                <span>自动下一题</span>
              </label>
              <button
                type="button"
                className="btn btn-sm"
                onClick={randomQuestion}
                disabled={session.length === 0}
              >
                <Shuffle size={13} />
                随机抽题
              </button>
              {onOpenAnalytics ? (
                <button type="button" className="btn btn-sm" onClick={onOpenAnalytics}>
                  错误统计图
                </button>
              ) : null}
            </div>
          </div>

          {/* 答题主卡 */}
          {!currentQuestion ? (
            <div className="card pol517-empty">
              {isWrongMode && wrongEntriesCount === 0 ? (
                <>
                  <h3>错题本为空</h3>
                  <p className="small muted">答错的题目会自动汇集到这里。</p>
                  <button type="button" className="btn btn-primary btn-sm" onClick={clearFilters}>
                    去刷题
                  </button>
                </>
              ) : isWrongMode && !prefs.wrongShowAll && allWrongMastered ? (
                <>
                  <h3>未掌握错题已清零</h3>
                  <p className="small muted">可勾选“包含已掌握”回顾全部历史错题。</p>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => updatePrefs({ wrongShowAll: true })}
                  >
                    查看全部错题
                  </button>
                </>
              ) : (
                <>
                  <h3>没有符合条件的题目</h3>
                  <p className="small muted">放宽筛选条件或清空搜索关键词后重试。</p>
                  <button type="button" className="btn btn-primary btn-sm" onClick={clearFilters}>
                    清空筛选
                  </button>
                </>
              )}
            </div>
          ) : (
            <article
              ref={cardRef}
              className="card pol517-qcard"
              onContextMenu={(event) => {
                if (!isFinePointer || activeSubmitted || !selectedLetters.length) return;
                event.preventDefault();
                submitCurrent();
              }}
            >
              <div className="pol517-qtop">
                <div className="pol517-qpos num">
                  <strong>
                    第 {currentIndex + 1} / {session.length} 题
                  </strong>
                  <span className="small muted">原题号 {pad3(currentQuestion.id)}</span>
                </div>
                <button
                  type="button"
                  className={`btn btn-sm${isFav ? " pol517-fav-active" : ""}`}
                  aria-pressed={isFav}
                  onClick={toggleFavorite}
                >
                  <Star size={13} fill={isFav ? "currentColor" : "none"} />
                  {isFav ? "已收藏" : "收藏"}
                </button>
              </div>

              <div className="pol517-meta">
                <span
                  className={`pill ${
                    currentQuestion.type === "多选" ? "danger" : "primary"
                  }`}
                >
                  {currentQuestion.type}
                </span>
                <span className="pol517-tag">
                  {currentQuestion.subject} · 第{pad2(currentQuestion.chapterNo)}章{" "}
                  {currentQuestion.chapter}
                </span>
                {(currentQuestion.knowledge ?? []).map((k) => (
                  <span key={`${k.no}-${k.title}`} className="pol517-tag pol517-tag-kp">
                    知识点 {pad3(k.no)} {k.title}
                  </span>
                ))}
                {currentQuestion.source ? (
                  <span className="pol517-tag">
                    {currentQuestion.isMock ? "模拟" : "真题"} · {currentQuestion.source}
                  </span>
                ) : null}
                {wrongEntry ? (
                  <span
                    className={`pill ${wrongEntry.mastered ? "success" : "danger"}`}
                  >
                    错题{wrongEntry.count > 1 ? ` ×${wrongEntry.count}` : ""}
                    {wrongEntry.mastered ? " · 已掌握" : ""}
                  </span>
                ) : null}
              </div>

              <h3 className="pol517-stem">{currentQuestion.stem}</h3>

              <div className="pol517-options">
                {optionLetters.map((letter) => {
                  const picked = selectedLetters.includes(letter);
                  const isCorrectOpt = answerSet.has(letter);
                  const cls = ["pol517-option"];
                  if (activeSubmitted) {
                    if (isCorrectOpt) cls.push("is-correct");
                    if (picked && !isCorrectOpt) cls.push("is-wrong");
                  } else if (picked) {
                    cls.push("is-selected");
                  }
                  const mark = activeSubmitted
                    ? isCorrectOpt
                      ? "✓"
                      : picked
                        ? "✗"
                        : ""
                    : "";
                  return (
                    <button
                      key={letter}
                      type="button"
                      className={cls.join(" ")}
                      disabled={activeSubmitted}
                      aria-pressed={picked}
                      onClick={() => selectLetter(letter)}
                    >
                      <span className="pol517-letter">{letter}</span>
                      <span className="pol517-opt-text">{currentQuestion.options[letter]}</span>
                      {mark ? (
                        <span className="pol517-opt-mark" aria-hidden="true">
                          {mark}
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>

              {!activeSubmitted ? (
                <div className="pol517-action-row">
                  <span className="small muted">
                    {selectedLetters.length > 0
                      ? isFinePointer
                        ? `已选 ${selectedLetters.join("")} · 右键或 Enter 提交`
                        : `已选 ${selectedLetters.join("")}`
                      : currentQuestion.type === "多选"
                        ? "选择所有正确选项"
                        : "选择一个选项"}
                  </span>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={selectedLetters.length === 0 || submitting}
                    onClick={submitCurrent}
                  >
                    {submitting ? "判题中…" : "提交答案"}
                  </button>
                </div>
              ) : (
                <div
                  className={`pol517-result ${
                    activeRecord?.correct ? "is-correct" : "is-wrong"
                  }`}
                  role="status"
                >
                  <div className="pol517-result-main">
                    <strong>{activeRecord?.correct ? "回答正确" : "回答错误"}</strong>
                    <span className="small num">
                      你的答案：{activeRecord?.selected || "未作答"} · 正确答案：
                      {currentRevealed?.answer || "--"}
                    </span>
                  </div>
                  <div className="actions-row">
                    <TutorActionButton
                      role="politics_guard"
                      domain="politics"
                      prompt={buildTutorPrompt(
                        currentQuestion,
                        activeRecord?.selected ?? "",
                        currentRevealed,
                      )}
                      label="问 AI 排雷"
                    />
                    <button type="button" className="btn btn-sm" onClick={redoCurrent}>
                      重做本题
                    </button>
                  </div>
                </div>
              )}

              {activeSubmitted ? (
                <div className="pol517-explain">
                  <div className="pol517-explain-head">答案解析</div>
                  {currentRevealed?.explanation?.length ? (
                    <div className="pol517-explain-body">
                      {currentRevealed.explanation.map((p, idx) => (
                        <p key={idx}>{p}</p>
                      ))}
                    </div>
                  ) : (currentRevealed?.explanationTags ?? currentQuestion.explanationTags).includes(
                      "帽子题",
                    ) ? (
                    <p className="small muted">本题为帽子题，建议直接背记核心定位词与答案。</p>
                  ) : (
                    <p className="small muted">本题暂未附逐项解析，可点击上方“问 AI 排雷”展开拆解。</p>
                  )}
                </div>
              ) : null}

              <div className="pol517-nav">
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={currentIndex <= 0}
                  onClick={prevQuestion}
                >
                  ← 上一题
                </button>
                <span className="pol517-kbd-hint tiny muted">
                  A–E 选择 · Enter 提交 · 空格 下一题 · ← → 翻题
                </span>
                <button
                  type="button"
                  className={`btn btn-sm${activeSubmitted ? " btn-primary" : ""}`}
                  disabled={currentIndex < 0 || currentIndex >= session.length - 1}
                  onClick={nextQuestion}
                >
                  下一题 →
                </button>
              </div>
            </article>
          )}

          {/* 折叠式答题卡 */}
          <details className="card pol517-sheet">
            <summary className="pol517-sheet-summary">
              <span className="pol517-sheet-title">答题卡</span>
              <span className="small muted num">
                本范围 {session.length} 题 · {isWrongMode ? "本轮已做" : "已做"} {doneInScope} 题
              </span>
            </summary>
            <div className="pol517-sheet-body">
              <div className="pol517-legend tiny muted" aria-hidden="true">
                <span>
                  <i className="pol517-dot is-correct" /> 答对
                </span>
                <span>
                  <i className="pol517-dot is-wrong" /> 答错
                </span>
                <span>
                  <i className="pol517-dot" /> 未做
                </span>
                <span>
                  <i className="pol517-dot is-current" /> 当前
                </span>
              </div>
              {session.length === 0 ? (
                <p className="small muted">当前没有符合条件的题目。</p>
              ) : (
                <div className="pol517-sheet-grid">
                  {session.map((id) => {
                    const rec = displayRecord(id);
                    const cls = ["pol517-cell", "num"];
                    if (rec) cls.push(rec.correct ? "is-correct" : "is-wrong");
                    if (id === currentId) cls.push("is-current");
                    const label = rec ? (rec.correct ? "答对" : "答错") : "未做";
                    return (
                      <button
                        key={id}
                        type="button"
                        className={cls.join(" ")}
                        aria-label={`第 ${id} 题，${label}`}
                        onClick={() => goTo(id, true)}
                      >
                        {pad3(id)}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </details>
        </div>
      </div>

      {/* 清空记录确认弹窗 */}
      {resetOpen ? (
        <ModalDialog
          open={resetOpen}
          onClose={() => setResetOpen(false)}
          title="清空刷题记录"
          actions={
            <>
              <button type="button" className="btn" onClick={() => setResetOpen(false)}>
                取消
              </button>
              <button type="button" className="btn btn-danger" onClick={confirmReset}>
                确认清空
              </button>
            </>
          }
        >
          <div className="stack-sm">
            <p className="small">将清空帽子题 500 题库中的全部作答记录、错题本及同步至全局的题库错题。</p>
            <label className="pol517-check-label">
              <input
                type="checkbox"
                checked={resetClearFavs}
                onChange={(e) => setResetClearFavs(e.target.checked)}
              />
              <span>同时清空收藏题目</span>
            </label>
          </div>
        </ModalDialog>
      ) : null}

      {/* 导入旧记录弹窗 */}
      {importOpen ? (
        <ModalDialog
          open={importOpen}
          onClose={() => setImportOpen(false)}
          title="导入旧版刷题记录"
          actions={
            <>
              <button type="button" className="btn" onClick={() => setImportOpen(false)}>
                取消
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={importBusy || !importJsonText.trim()}
                onClick={handleImportFromText}
              >
                {importBusy ? "导入中…" : "合并导入"}
              </button>
            </>
          }
        >
          <div className="stack-sm">
            {hasLegacyLocal ? (
              <div className="card-inner row-between">
                <span className="small">检测到当前浏览器存在旧版刷题记录</span>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={importBusy}
                  onClick={handleImportFromBrowser}
                >
                  一键读取并合并
                </button>
              </div>
            ) : null}
            <label className="small" htmlFor="pol517-import-json">
              粘贴旧版记录 JSON（非破坏合并，保留较新作答与全部收藏）
            </label>
            <textarea
              id="pol517-import-json"
              className="textarea mono"
              rows={6}
              placeholder='{"records": {...}, "wrongBook": {...}, "favorites": {...}}'
              value={importJsonText}
              onChange={(e) => setImportJsonText(e.target.value)}
            />
          </div>
        </ModalDialog>
      ) : null}
    </div>
  );
}
