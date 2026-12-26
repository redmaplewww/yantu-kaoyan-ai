import { useState } from "react";
import { Volume2 } from "lucide-react";
import { api } from "../api";
import { useResource } from "../useResource";
import {
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Pill,
  SegmentedControl,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const ENG_SCOPE_OPTIONS = [
  { id: "eng1", label: "英语一" },
  { id: "eng2", label: "英语二" },
];

const ENG_SUB_TABS = [
  { id: "vocab", label: "语境背单词引擎" },
  { id: "reading", label: "待读池与精读工作台" },
  { id: "trans", label: "四步翻译教练" },
  { id: "writing", label: "写作习惯与真题精批" },
  { id: "sense", label: "语感培养工坊" },
  { id: "mock", label: "英语模拟题与 7 类资料" },
];

const CHUNKS = [
  "The challenge",
  "that researchers face",
  "is not merely",
  "collecting vast datasets,",
  "but interpreting them",
  "without distorting local context.",
];

export default function EnglishWorkshopView() {
  const [scope, setScope] = useState("eng2");
  const [tab, setTab] = useState("vocab");
  const [vocabMode, setVocabMode] = useState("flip"); // flip | choice | cloze | spell
  const [flipped, setFlipped] = useState(false);
  const [wordIdx, setWordIdx] = useState(0);
  const [spellInput, setSpellInput] = useState("");
  const [storyData, setStoryData] = useState<any>(null);
  const [quizItems, setQuizItems] = useState<any[]>([]);

  const [selectedRead, setSelectedRead] = useState<any>(null);
  const [lookupRes, setLookupRes] = useState<any>(null);
  const [syntaxRes, setSyntaxRes] = useState<any>(null);
  const [readQuiz, setReadQuiz] = useState<any[]>([]);
  const [readAns, setReadAns] = useState<Record<string, string>>({});
  const [readQuizRes, setReadQuizRes] = useState<any>(null);

  const [readTitle, setReadTitle] = useState("");
  const [readText, setReadText] = useState("");
  const [transText, setTransText] = useState("");
  const [transGrade, setTransGrade] = useState<any>(null);
  const [essayText, setEssayText] = useState("");
  const [essayGrade, setEssayGrade] = useState<any>(null);

  const [corpusExpr, setCorpusExpr] = useState("");
  const [chunkIdx, setChunkIdx] = useState(0);
  const [ttsRate, setTtsRate] = useState(1.0);
  const [notice, setNotice] = useState("");

  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get(`/api/english/workspace?eng_type=${encodeURIComponent(scope)}`),
    [scope],
  );
  const { data: corpusData, reload: reloadCorpus } = useResource<Record<string, any>>(
    () => api.get("/api/english/corpus"),
    [],
  );
  const { data: matData } = useResource<Record<string, any>>(() => api.get("/api/english/materials"), []);

  const words: any[] = data?.vocab ?? [];
  const readings: any[] = data?.reading_items ?? [];
  const curWord = words[wordIdx % Math.max(1, words.length)];

  const speakEnglish = (text: string, rate = ttsRate) => {
    if (!("speechSynthesis" in window)) {
      setNotice("当前浏览器不支持原生朗读");
      return;
    }
    window.speechSynthesis.cancel();
    const utt = new SpeechSynthesisUtterance(text);
    utt.lang = "en-US";
    utt.rate = rate;
    window.speechSynthesis.speak(utt);
  };

  const switchVocabMode = async (mode: string) => {
    setVocabMode(mode);
    setFlipped(false);
    if (mode !== "flip") {
      try {
        const res = await api.get<any>(`/api/english/vocab/quiz?mode=${encodeURIComponent(mode)}`);
        setQuizItems(res.items ?? []);
      } catch {
        /* 保持空 */
      }
    }
  };

  const rateWord = async (rating: string, targetWordId?: string) => {
    const wordId = targetWordId ?? curWord?.word_id;
    if (!wordId) return;
    try {
      await api.post("/api/english/vocab/rate", { word_id: wordId, rating });
      setFlipped(false);
      setSpellInput("");
      setWordIdx((i) => i + 1);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "评分失败");
    }
  };

  const toggleNotebook = async (wordId: string) => {
    if (!wordId) return;
    try {
      const res = await api.post<any>("/api/english/notebook", { word_id: wordId });
      setNotice(res.in_notebook ? "已加入顽固生词本" : "已移出生词本");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "更新失败");
    }
  };

  const buildStubbornStory = async () => {
    try {
      const res = await api.post<any>("/api/english/vocab/story", {});
      setStoryData(res);
    } catch (e: any) {
      setNotice(e?.message || "生成失败");
    }
  };

  const openReading = async (item: any) => {
    setSelectedRead(item);
    setReadQuizRes(null);
    setReadAns({});
    setLookupRes(null);
    try {
      const [quiz, syn] = await Promise.all([
        api.get<any>(`/api/english/reading/quiz?item_id=${encodeURIComponent(item.id)}`),
        api.post<any>("/api/english/reading/analyze", { sentence: (item.content_en || "").split(".")[0] }),
      ]);
      setReadQuiz(quiz.questions ?? []);
      setSyntaxRes(syn);
    } catch {
      /* 忽略 */
    }
  };

  const clickWordLookup = async (rawToken: string) => {
    const cleaned = rawToken.replace(/[^A-Za-z'-]/g, "");
    if (cleaned.length < 2) return;
    try {
      const res = await api.post<any>("/api/english/reading/lookup", { word: cleaned });
      setLookupRes(res.word);
    } catch {
      /* 忽略 */
    }
  };

  const submitReadQuiz = async () => {
    if (!selectedRead) return;
    try {
      const res = await api.post<any>("/api/english/reading/quiz/submit", {
        item_id: selectedRead.id,
        answers: readAns,
      });
      setReadQuizRes(res);
    } catch (e: any) {
      setNotice(e?.message || "交卷失败");
    }
  };

  const importReading = async () => {
    if (!readTitle.trim() || !readText.trim()) {
      setNotice("请填写文章标题与英文正文");
      return;
    }
    try {
      await api.post("/api/english/reading/import", {
        title: readTitle.trim(),
        source_label: "自定义导入",
        eng_type: scope,
        content_en: readText.trim(),
        difficulty_stars: 3,
      });
      setReadTitle("");
      setReadText("");
      setNotice("已加入英语待读队列");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "导入失败");
    }
  };

  const gradeSub = async (subject: "eng_trans" | "eng_essay", title: string, input: string, onDone: (res: any) => void) => {
    if (!input.trim()) return;
    try {
      const res = await api.post<any>("/api/subjective/grade", { subject, prompt_title: title, user_input: input.trim() });
      onDone(res);
      setNotice(`批改完成：预估得分 ${res.estimated_score}`);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "批改失败");
    }
  };

  const addCorpus = async () => {
    if (!corpusExpr.trim()) return;
    try {
      await api.post("/api/english/corpus", { category: "反模板佳句", expr: corpusExpr.trim() });
      setCorpusExpr("");
      reloadCorpus();
      setNotice("已收藏至个人高分语料库");
    } catch (e: any) {
      setNotice(e?.message || "保存失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载英语工坊…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;

  const curQuizItem = quizItems[wordIdx % Math.max(1, quizItems.length)];

  return (
    <div className="view">
      <div className="view-head">
        <h2>英语工坊</h2>
        <div className="actions-row">
          <SegmentedControl options={ENG_SCOPE_OPTIONS} value={scope} onChange={setScope} label="英语卷种" />
          <TutorActionButton
            role="english_coach"
            domain={scope}
            prompt="请给我拆解一句考研长难句并指出常见偷换概念干扰项。"
            label="请教英语教练"
          />
        </div>
      </div>

      {notice ? (
        <div className="notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>关闭</button>
        </div>
      ) : null}

      <Tabs idPrefix="eng-sub" tabs={ENG_SUB_TABS} value={tab} onChange={setTab} label="英语工坊模块" />

      <TabPanel idPrefix="eng-sub" id="vocab" active={tab === "vocab"}>
        <div className="stack">
          <div className="row-between wrap">
            <SegmentedControl
              options={[
                { id: "flip", label: "立体翻卡" },
                { id: "choice", label: "看英选义" },
                { id: "cloze", label: "语境填空" },
                { id: "spell", label: "拼写默写" },
              ]}
              value={vocabMode}
              onChange={switchVocabMode}
              label="背词模式"
            />
            <button type="button" className="btn btn-primary btn-sm" onClick={buildStubbornStory}>
              顽固词串词短文
            </button>
          </div>

          {vocabMode === "flip" && curWord ? (
            <div className="flashcard-stage">
              <div className="row-between">
                <Pill tone="warning">熟词僻义高频</Pill>
                <div className="actions-row">
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => speakEnglish(curWord.lemma)}>
                    <Volume2 size={14} /> 发音
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleNotebook(curWord.word_id)}>
                    {curWord.in_notebook ? "已在生词本" : "加入生词本"}
                  </button>
                  <span className="small muted num">{(wordIdx % words.length) + 1} / {words.length}</span>
                </div>
              </div>
              <div className="flashcard-word">
                <div className="flashcard-lemma">{curWord.lemma}</div>
                <div className="flashcard-phonetic">{curWord.phonetic}</div>
              </div>
              {flipped ? (
                <div className="flashcard-meaning">
                  <div className="small"><strong>释义：</strong>{curWord.base_meaning}</div>
                  <div className="card-inner is-subtle small" style={{ fontFamily: "var(--font-serif)" }}>
                    {curWord.exam_sentence}
                  </div>
                </div>
              ) : (
                <div style={{ textAlign: "center" }}>
                  <button type="button" className="btn" onClick={() => setFlipped(true)}>翻转查看释义与真题原句</button>
                </div>
              )}
              <div className="actions-row" style={{ justifyContent: "center" }}>
                <button type="button" className="btn btn-danger btn-sm" onClick={() => rateWord("again")}>重来</button>
                <button type="button" className="btn btn-warning btn-sm" onClick={() => rateWord("hard")}>模糊</button>
                <button type="button" className="btn btn-success btn-sm" onClick={() => rateWord("good")}>认识</button>
                <button type="button" className="btn btn-primary btn-sm" onClick={() => rateWord("easy")}>牢记</button>
              </div>
            </div>
          ) : curQuizItem ? (
            <FrameSection title={vocabMode === "choice" ? "看英选义" : vocabMode === "cloze" ? "真题语境填空" : "拼写默写"}>
              <div className="stack-sm">
                <div className="card-inner is-subtle">
                  <strong>{vocabMode === "choice" ? curQuizItem.lemma : curQuizItem.sentence_blank}</strong>
                  <div className="small muted" style={{ marginTop: 4 }}>
                    {vocabMode === "spell" ? `提示释义：${curQuizItem.answer_meaning}` : curQuizItem.exam_source}
                  </div>
                </div>
                {vocabMode === "spell" ? (
                  <div className="row">
                    <input className="input" placeholder="输入英文单词" value={spellInput} onChange={(e) => setSpellInput(e.target.value)} />
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => {
                        const ok = spellInput.trim().toLowerCase() === String(curQuizItem.lemma).toLowerCase();
                        setNotice(ok ? "拼写完全正确！" : `正确拼写：${curQuizItem.lemma}`);
                        if (ok) void rateWord("good", curQuizItem.word_id);
                      }}
                    >
                      核对
                    </button>
                  </div>
                ) : (
                  <div className="grid-2">
                    {(curQuizItem.options ?? []).map((opt: string) => (
                      <button
                        key={opt}
                        type="button"
                        className="btn"
                        onClick={() => {
                          const ok = opt === curQuizItem.answer_meaning;
                          setNotice(ok ? `答对：${curQuizItem.lemma}` : `正确释义：${curQuizItem.answer_meaning}`);
                          void rateWord(ok ? "good" : "again", curQuizItem.word_id);
                        }}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </FrameSection>
          ) : null}

          {storyData ? (
            <FrameSection title="顽固生词串词微短文">
              <div className="stack-sm small">
                <div className="syntax-demo">{storyData.story_en}</div>
                <div className="muted">{storyData.story_zh}</div>
              </div>
            </FrameSection>
          ) : null}
        </div>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="reading" active={tab === "reading"}>
        <div className="stack">
          <div className="grid-2">
            <FrameSection title="待读文章队列（点击开启交互精读）">
              {readings.length === 0 ? (
                <Empty>队列暂无文章。</Empty>
              ) : (
                <div className="stack-sm">
                  {readings.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      className={`card-inner row-between${selectedRead?.id === r.id ? " is-subtle" : ""}`}
                      style={{ cursor: "pointer", width: "100%", textAlign: "left" }}
                      onClick={() => openReading(r)}
                    >
                      <div>
                        <strong>{r.title}</strong>
                        <div className="small muted">{r.source_label} · 约 {r.est_minutes ?? 15} 分钟</div>
                      </div>
                      <Pill>{r.status}</Pill>
                    </button>
                  ))}
                </div>
              )}
            </FrameSection>

            <FrameSection title="导入外刊 / 待读文章">
              <div className="stack-sm">
                <input className="input" placeholder="文章标题" value={readTitle} onChange={(e) => setReadTitle(e.target.value)} />
                <textarea className="textarea" rows={3} placeholder="粘贴英文正文" value={readText} onChange={(e) => setReadText(e.target.value)} />
                <button type="button" className="btn btn-primary" onClick={importReading}>加入待读池</button>
              </div>
            </FrameSection>
          </div>

          {selectedRead ? (
            <FrameSection title={`精读：${selectedRead.title}（点击任意英文单词查释义）`}>
              <div className="stack">
                <div className="syntax-demo" style={{ lineHeight: 2.0 }}>
                  {String(selectedRead.content_en || "").split(/\s+/).map((tok, i) => (
                    <span
                      key={i}
                      style={{ cursor: "pointer", marginRight: 5 }}
                      onClick={() => clickWordLookup(tok)}
                    >
                      {tok}
                    </span>
                  ))}
                </div>
                {lookupRes ? (
                  <div className="card-inner row-between small">
                    <span><strong>{lookupRes.lemma}</strong> {lookupRes.phonetic} — {lookupRes.base_meaning}</span>
                    {lookupRes.word_id ? (
                      <button type="button" className="btn btn-sm" onClick={() => toggleNotebook(lookupRes.word_id)}>
                        收入生词本
                      </button>
                    ) : null}
                  </div>
                ) : null}
                {syntaxRes ? (
                  <div className="card-inner is-subtle small">
                    <strong>首句主干提示：</strong>{syntaxRes.main_clause}（转折信号：{(syntaxRes.pivots ?? []).join("/") || "无"}）
                  </div>
                ) : null}
                {readQuiz.length > 0 ? (
                  <div className="stack-sm">
                    {readQuiz.map((q) => (
                      <div key={q.id} className="card-inner stack-sm">
                        <strong className="small">{q.question}</strong>
                        <div className="stack-sm">
                          {q.options.map((o: any) => (
                            <button
                              key={o.key}
                              type="button"
                              className={`btn btn-sm${readAns[q.id] === o.key ? " btn-primary" : ""}`}
                              style={{ justifyContent: "flex-start" }}
                              onClick={() => setReadAns((p) => ({ ...p, [q.id]: o.key }))}
                            >
                              {o.key}. {o.text}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}
                    <button type="button" className="btn btn-primary" onClick={submitReadQuiz}>提交并分析干扰项</button>
                    {readQuizRes ? (
                      <div className="card-inner is-subtle small stack-sm">
                        <strong>正确：{readQuizRes.correct}/{readQuizRes.total}</strong>
                        {(readQuizRes.results ?? []).map((r: any) => (
                          <div key={r.id}>
                            {r.id}: {r.ok ? "正确" : `误选(${r.distractor_type || "偏差"}) → 应选 ${r.answer}`} · {r.analysis}
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </FrameSection>
          ) : null}
        </div>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="trans" active={tab === "trans"}>
        <FrameSection title="四步翻译教练（划干 → 直译 → 重组 → 查漏）">
          <div className="stack-sm">
            <div className="syntax-demo">
              Habits formed in early adulthood tend to persist far longer than we consciously anticipate.
            </div>
            <textarea className="textarea" rows={3} placeholder="写下你的译文" value={transText} onChange={(e) => setTransText(e.target.value)} />
            <button type="button" className="btn btn-primary" onClick={() => gradeSub("eng_trans", "长难句翻译练习", transText, (r) => setTransGrade(r))}>
              提交并即时采分精批
            </button>
            {transGrade ? (
              <div className="card-inner is-subtle small stack-sm">
                <strong>预估得分：{transGrade.estimated_score} / 15</strong>
                <div>{transGrade.annotated_feedback_md}</div>
              </div>
            ) : null}
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="writing" active={tab === "writing"}>
        <div className="grid-2">
          <FrameSection title="写作五档精批与套话排雷">
            <div className="stack-sm">
              <textarea className="textarea" rows={6} placeholder="输入功能段仿写或大小作文全文" value={essayText} onChange={(e) => setEssayText(e.target.value)} />
              <button type="button" className="btn btn-primary" onClick={() => gradeSub("eng_essay", "英语写作精批", essayText, (r) => setEssayGrade(r))}>
                即时批改评分
              </button>
              {essayGrade ? (
                <div className="card-inner is-subtle small stack-sm">
                  <strong>{essayGrade.tier} · {essayGrade.estimated_score} / 20</strong>
                  <div>{essayGrade.annotated_feedback_md}</div>
                </div>
              ) : null}
            </div>
          </FrameSection>

          <FrameSection title="个人反模板高分语料库">
            <div className="stack-sm">
              <div className="row">
                <input className="input" placeholder="收藏一句你的高级表达" value={corpusExpr} onChange={(e) => setCorpusExpr(e.target.value)} />
                <button type="button" className="btn btn-sm" onClick={addCorpus}>收藏</button>
              </div>
              {(corpusData?.items ?? []).map((it: any) => (
                <div key={it.id} className="card-inner small">
                  <strong>{it.category}</strong>
                  <div style={{ fontFamily: "var(--font-serif)" }}>{it.expr}</div>
                  {it.note ? <div className="muted">{it.note}</div> : null}
                </div>
              ))}
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="sense" active={tab === "sense"}>
        <FrameSection
          title="意群视读与变速跟读"
          actions={
            <div className="actions-row">
              {[0.8, 1.0, 1.2].map((rate) => (
                <button key={rate} type="button" className={`btn btn-sm${ttsRate === rate ? " btn-primary" : ""}`} onClick={() => setTtsRate(rate)}>
                  {rate}x
                </button>
              ))}
              <button type="button" className="btn btn-sm" onClick={() => speakEnglish(CHUNKS.join(" "), ttsRate)}>
                <Volume2 size={14} /> 朗读整句
              </button>
            </div>
          }
        >
          <div className="stack">
            <div className="chunk-spotlight">
              {CHUNKS.map((c, idx) => (
                <span key={idx} className={`chunk-span${idx === chunkIdx ? " active" : idx < chunkIdx ? " read" : ""}`}>
                  {c}
                </span>
              ))}
            </div>
            <div className="actions-row">
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setChunkIdx((i) => (i + 1) % CHUNKS.length)}>
                推进下一意群
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setChunkIdx(0)}>回到句首</button>
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="mock" active={tab === "mock"}>
        <FrameSection title="英语模拟与 8 类专题资料">
          <div className="kv-grid">
            {(matData?.items ?? []).map((m: any) => (
              <div key={m.id} className="card-inner stack-sm">
                <div className="row-between">
                  <strong>{m.name}</strong>
                  <TutorActionButton
                    role="english_coach"
                    domain={scope}
                    prompt={`请为我生成一份「${m.name}」精简复习卡。`}
                    label="定制"
                  />
                </div>
                <div className="small muted">{m.summary}</div>
              </div>
            ))}
          </div>
        </FrameSection>
      </TabPanel>
    </div>
  );
}
