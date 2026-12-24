import { useState } from "react";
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
  const [flipped, setFlipped] = useState(false);
  const [wordIdx, setWordIdx] = useState(0);
  const [chunkIdx, setChunkIdx] = useState(0);

  const [readTitle, setReadTitle] = useState("");
  const [readText, setReadText] = useState("");
  const [transText, setTransText] = useState("");
  const [essayText, setEssayText] = useState("");
  const [notice, setNotice] = useState("");

  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get(`/api/english/workspace?eng_type=${encodeURIComponent(scope)}`),
    [scope],
  );

  const words: any[] = data?.vocab ?? data?.words ?? [];
  const readings: any[] = data?.reading_items ?? data?.readings ?? [];
  const curWord = words[wordIdx % Math.max(1, words.length)];

  const rateWord = async (rating: string) => {
    if (!curWord) return;
    try {
      await api.post("/api/english/vocab/rate", { word_id: curWord.word_id, rating });
      setFlipped(false);
      setWordIdx((i) => i + 1);
      reload();
    } catch (e: any) {
      setNotice(e?.message || "评分失败");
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

  const submitSub = async (subject: string, title: string, input: string, clear: () => void) => {
    if (!input.trim()) return;
    try {
      await api.post("/api/subjective/submit", { subject, prompt_title: title, user_input: input.trim() });
      clear();
      setNotice("作答已存档");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载英语工坊…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;

  return (
    <div className="view">
      <div className="view-head">
        <h2>英语工坊</h2>
        <div className="actions-row">
          <SegmentedControl
            options={ENG_SCOPE_OPTIONS}
            value={scope}
            onChange={setScope}
            label="英语卷种"
          />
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
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice("")}>
            关闭
          </button>
        </div>
      ) : null}

      <Tabs idPrefix="eng-sub" tabs={ENG_SUB_TABS} value={tab} onChange={setTab} label="英语工坊模块" />

      <TabPanel idPrefix="eng-sub" id="vocab" active={tab === "vocab"}>
        {!curWord ? (
          <Empty>暂无待背词卡。</Empty>
        ) : (
          <div className="flashcard-stage">
            <div className="row-between">
              <Pill tone="warning">熟词僻义高频</Pill>
              <span className="small muted num">
                {words.length ? `${(wordIdx % words.length) + 1} / ${words.length}` : "—"}
              </span>
            </div>

            <div className="flashcard-word">
              <div className="flashcard-lemma">{curWord.lemma}</div>
              <div className="flashcard-phonetic">{curWord.phonetic}</div>
            </div>

            {flipped ? (
              <div className="flashcard-meaning">
                <div className="small">
                  <strong>释义：</strong>
                  {curWord.base_meaning}
                </div>
                <div className="card-inner is-subtle small" style={{ fontFamily: "var(--font-serif)" }}>
                  {curWord.exam_sentence}
                </div>
              </div>
            ) : (
              <div style={{ textAlign: "center" }}>
                <button type="button" className="btn" onClick={() => setFlipped(true)}>
                  翻转查看释义与真题原句
                </button>
              </div>
            )}

            <div className="actions-row" style={{ justifyContent: "center" }}>
              <button type="button" className="btn btn-danger btn-sm" onClick={() => rateWord("again")}>
                重来
              </button>
              <button type="button" className="btn btn-warning btn-sm" onClick={() => rateWord("hard")}>
                模糊
              </button>
              <button type="button" className="btn btn-success btn-sm" onClick={() => rateWord("good")}>
                认识
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => rateWord("easy")}>
                牢记
              </button>
            </div>
          </div>
        )}
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="reading" active={tab === "reading"}>
        <div className="stack">
          <FrameSection
            title="长难句骨架拆解示范"
            actions={
              <div className="chips">
                <span className="small syn-main">主干</span>
                <span className="small syn-clause">从句</span>
                <span className="small syn-pivot">转折</span>
              </div>
            }
          >
            <div className="syntax-demo">
              <span className="syn-main">The challenge</span>{" "}
              <span className="syn-clause">that researchers face</span>{" "}
              <span className="syn-pivot">is not merely</span>{" "}
              <span className="syn-main">collecting vast datasets</span>,{" "}
              <span className="syn-pivot">but</span>{" "}
              <span className="syn-main">interpreting them</span>{" "}
              <span className="syn-mod">without distorting local context</span>.
            </div>
          </FrameSection>

          <div className="grid-2">
            <FrameSection title="待读文章队列">
              {readings.length === 0 ? (
                <Empty>队列暂无文章。</Empty>
              ) : (
                <div className="stack-sm">
                  {readings.map((r) => (
                    <div key={r.id} className="card-inner row-between">
                      <div>
                        <strong>{r.title}</strong>
                        <div className="small muted">
                          {r.source_label} · 约 {r.est_minutes ?? 15} 分钟
                        </div>
                      </div>
                      <Pill>{r.status}</Pill>
                    </div>
                  ))}
                </div>
              )}
            </FrameSection>
            <FrameSection title="导入外刊 / 待读文章">
              <div className="stack-sm">
                <input
                  className="input"
                  placeholder="文章标题"
                  value={readTitle}
                  onChange={(e) => setReadTitle(e.target.value)}
                />
                <textarea
                  className="textarea"
                  rows={4}
                  placeholder="粘贴英文正文"
                  value={readText}
                  onChange={(e) => setReadText(e.target.value)}
                />
                <div>
                  <button type="button" className="btn btn-primary" onClick={importReading}>
                    加入待读池
                  </button>
                </div>
              </div>
            </FrameSection>
          </div>
        </div>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="trans" active={tab === "trans"}>
        <FrameSection title="四步翻译教练（划干 → 直译 → 重组 → 查漏）">
          <div className="stack-sm">
            <div className="syntax-demo">
              Habits formed in early adulthood tend to persist far longer than we consciously anticipate.
            </div>
            <textarea
              className="textarea"
              rows={3}
              placeholder="写下你的译文"
              value={transText}
              onChange={(e) => setTransText(e.target.value)}
            />
            <div>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => submitSub("eng_trans", "长难句翻译练习", transText, () => setTransText(""))}
              >
                提交翻译存档
              </button>
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="writing" active={tab === "writing"}>
        <FrameSection title="写作微习惯与真题批改">
          <div className="stack-sm">
            <textarea
              className="textarea"
              rows={6}
              placeholder="输入功能段仿写或大小作文全文"
              value={essayText}
              onChange={(e) => setEssayText(e.target.value)}
            />
            <div>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => submitSub("eng_essay", "英语写作练习", essayText, () => setEssayText(""))}
              >
                提交作文存档
              </button>
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="sense" active={tab === "sense"}>
        <FrameSection
          title="意群视读推进器"
          actions={
            <span className="small muted num">
              意群 {chunkIdx + 1} / {CHUNKS.length}
            </span>
          }
        >
          <div className="stack">
            <div className="chunk-spotlight">
              {CHUNKS.map((c, idx) => (
                <span
                  key={idx}
                  className={`chunk-span${idx === chunkIdx ? " active" : idx < chunkIdx ? " read" : ""}`}
                >
                  {c}
                </span>
              ))}
            </div>
            <div className="actions-row">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => setChunkIdx((i) => (i + 1) % CHUNKS.length)}
              >
                推进下一意群
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setChunkIdx(0)}>
                回到句首
              </button>
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="eng-sub" id="mock" active={tab === "mock"}>
        <FrameSection title="英语模拟与 7 类资料">
          <div className="kv-grid">
            {["单词归类", "语法专题", "阅读技巧", "写作模板", "翻译技巧", "完形填空", "新题型", "3 小时全真套卷"].map((name) => (
              <div key={name} className="card-inner row-between">
                <strong>{name}</strong>
                <TutorActionButton
                  role="english_coach"
                  domain={scope}
                  prompt={`请为我生成一份「${name}」精简复习卡。`}
                  label="生成"
                />
              </div>
            ))}
          </div>
        </FrameSection>
      </TabPanel>
    </div>
  );
}
