import { useEffect, useState } from "react";
import { Download, Save, Send, ShieldCheck, UserPlus } from "lucide-react";
import { api, exportDownloadUrl, getActiveUserId, setActiveUserId } from "../api";
import { useResource } from "../useResource";
import type { Booklist, ProfileData, Thresholds } from "../types";
import {
  Empty,
  ErrorNotice,
  FrameSection,
  Loading,
  Pill,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const PROFILE_TABS = [
  { id: "twin", label: "三维考生画像" },
  { id: "targets", label: "志愿目标与主线书单" },
  { id: "modes", label: "场景模式与建议阈值" },
  { id: "backup", label: "纸电导出、备份与反馈" },
];

const SCENARIO_MODES = [
  {
    id: "fresh_conflict",
    title: "应届冲突周保底",
    detail: "遇期末考或毕设答辩周时自动切换保底不断线模式，兼顾秋招精力切分。",
  },
  {
    id: "second_war_blind",
    title: "二战脱产强化",
    detail: "强化脱提示盲测与每周复盘对话，防止第一遍“以为会了”形成虚假熟悉感。",
  },
  {
    id: "working_fragment",
    title: "在职碎片备考",
    detail: "工作日主攻高频考点与碎片任务，周末安排整块限时模考。",
  },
];

const BOOKLIST_SUBJECTS: { key: keyof Booklist; label: string }[] = [
  { key: "math", label: "数学" },
  { key: "english", label: "英语" },
  { key: "politics", label: "政治" },
  { key: "major", label: "专业课" },
];

const EMPTY_BOOKLIST: Booklist = {
  math: { textbook: "", workbook: "" },
  english: { textbook: "", workbook: "" },
  politics: { textbook: "", workbook: "" },
  major: { textbook: "", workbook: "" },
};

const TIER_LABEL: Record<string, string> = {
  reach: "冲刺",
  match: "稳妥",
  safe: "保底",
};

export default function ProfileSettingsView() {
  const { data, loading, error, reload } = useResource<ProfileData>(() => api.get("/api/profile"), []);
  const [tab, setTab] = useState("twin");
  const [form, setForm] = useState<ProfileData | null>(null);
  const [booklist, setBooklist] = useState<Booklist>(EMPTY_BOOKLIST);
  const [thresholds, setThresholds] = useState<Thresholds>({});
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ tone: "success" | "danger"; text: string } | null>(null);

  const [fbCat, setFbCat] = useState("feature");
  const [fbText, setFbText] = useState("");
  const [fbContact, setFbContact] = useState("");
  const [users, setUsers] = useState<any[]>([]);
  const [newUserName, setNewUserName] = useState("");

  useEffect(() => {
    api.get<{ users: any[] }>("/api/auth/users").then((res) => setUsers(res.users ?? [])).catch(() => {});
  }, []);

  const switchAccount = (uid: string) => {
    setActiveUserId(uid);
    reload();
    showNotice("success", `已切换至账号 ${uid}`);
  };

  const createGuest = async () => {
    try {
      const res = await api.post<any>("/api/auth/guest", {});
      if (res?.user_id) {
        setActiveUserId(res.user_id);
        const list = await api.get<{ users: any[] }>("/api/auth/users");
        setUsers(list.users ?? []);
        reload();
        showNotice("success", `已创建并进入独立游客空间：${res.display_name}`);
      }
    } catch (e: any) {
      showNotice("danger", e?.message || "创建游客账号失败");
    }
  };

  const registerLocal = async () => {
    if (!newUserName.trim()) return;
    try {
      const res = await api.post<any>("/api/auth/register", {
        username: newUserName.trim(),
        display_name: newUserName.trim(),
      });
      setNewUserName("");
      if (res?.user_id) {
        setActiveUserId(res.user_id);
        const list = await api.get<{ users: any[] }>("/api/auth/users");
        setUsers(list.users ?? []);
        reload();
        showNotice("success", `已注册并切换至：${res.display_name}`);
      }
    } catch (e: any) {
      showNotice("danger", e?.message || "注册失败");
    }
  };

  useEffect(() => {
    if (!data) return;
    setForm(data);
    setBooklist({
      math: { ...(data.booklist?.math ?? EMPTY_BOOKLIST.math) },
      english: { ...(data.booklist?.english ?? EMPTY_BOOKLIST.english) },
      politics: { ...(data.booklist?.politics ?? EMPTY_BOOKLIST.politics) },
      major: { ...(data.booklist?.major ?? EMPTY_BOOKLIST.major) },
    });
    setThresholds(data.thresholds ?? {});
  }, [data]);

  const showNotice = (tone: "success" | "danger", text: string) => {
    setNotice({ tone, text });
  };

  const handleSaveProfile = async (override?: Partial<ProfileData>) => {
    if (!form) return;
    setSaving(true);
    setNotice(null);
    try {
      const payload = {
        nickname: form.nickname,
        identity_type: form.identity_type,
        undergrad_school: form.undergrad_school ?? "",
        undergrad_major: form.undergrad_major ?? "",
        cet4_score: form.cet4_score ? Number(form.cet4_score) : null,
        cet6_score: form.cet6_score ? Number(form.cet6_score) : null,
        is_cross_exam: Boolean(form.is_cross_exam),
        exam_cycle: Number(form.exam_cycle) || 2027,
        target_date: form.target_date,
        math_type: form.math_type,
        eng_type: form.eng_type,
        major_mode: form.major_mode ?? "unified",
        major_code: form.major_code ?? "",
        daily_minutes: Number(form.daily_minutes) || 360,
        golden_hours: form.golden_hours ?? "08:30-11:30",
        explanation_level: form.explanation_level ?? "intuitive",
        anxiety_level: Number(form.anxiety_level) || 2,
        scenario_mode: form.scenario_mode ?? "fresh_conflict",
        booklist,
        ...override,
      };
      const updated = await api.put<ProfileData>("/api/profile", payload);
      setForm(updated);
      showNotice("success", "个人资料已保存并同步至备考画像");
    } catch (e: any) {
      showNotice("danger", e?.message || "保存失败，请稍后重试");
    } finally {
      setSaving(false);
    }
  };

  const handleSaveThresholds = async () => {
    setSaving(true);
    setNotice(null);
    try {
      await api.put("/api/profile/thresholds", thresholds);
      showNotice("success", "个人建议阈值已更新");
      reload();
    } catch (e: any) {
      showNotice("danger", e?.message || "保存阈值失败");
    } finally {
      setSaving(false);
    }
  };

  const handleFeedback = async () => {
    if (!fbText.trim()) {
      showNotice("danger", "请先填写建议或问题描述");
      return;
    }
    setSaving(true);
    setNotice(null);
    try {
      await api.post("/api/feedback", {
        category: fbCat,
        content: fbText.trim(),
        contact: fbContact.trim(),
      });
      setFbText("");
      setFbContact("");
      showNotice("success", "反馈已记录，感谢你的建议");
    } catch (e: any) {
      showNotice("danger", e?.message || "提交反馈失败");
    } finally {
      setSaving(false);
    }
  };

  if (loading && !form) return <Loading label="正在读取个人资料…" />;
  if (error && !form) return <ErrorNotice message={error} onRetry={reload} />;
  if (!form) return <Empty>暂未读取到个人资料。</Empty>;

  const weights = thresholds.daily_score_weights ?? {};
  const stoploss = thresholds.math_stoploss_minutes ?? {};
  const evo = thresholds.ukb_evolution ?? {};

  return (
    <div className="view">
      <div className="view-head">
        <h2>个人资料</h2>
        <div className="actions-row">
          <Pill tone="primary">{form.account_mode === "guest" ? "游客模式" : "本地账号"}</Pill>
          <TutorActionButton
            role="planner"
            domain="macro_policy"
            prompt="请根据我的三维考生画像检查当前备考目标与每日时间分配是否合理。"
            label="诊断我的画像"
            variant="primary"
          />
        </div>
      </div>

      {notice ? (
        <div className={`notice ${notice.tone === "success" ? "success" : "error"}`} role="status">
          <span>{notice.text}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice(null)}>
            关闭
          </button>
        </div>
      ) : null}

      <Tabs idPrefix="profile" tabs={PROFILE_TABS} value={tab} onChange={setTab} label="个人资料设置" />

      <TabPanel idPrefix="profile" id="twin" active={tab === "twin"}>
        <FrameSection
          title="三维考生画像"
          actions={
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={saving}
              onClick={() => handleSaveProfile()}
            >
              <Save size={14} />
              {saving ? "保存中…" : "保存画像"}
            </button>
          }
        >
          <div className="form-grid-3">
            <label className="field">
              <span>昵称</span>
              <input
                className="input"
                value={form.nickname ?? ""}
                onChange={(e) => setForm({ ...form, nickname: e.target.value })}
              />
            </label>
            <label className="field">
              <span>考生身份</span>
              <select
                className="select"
                value={form.identity_type}
                onChange={(e) => setForm({ ...form, identity_type: e.target.value })}
              >
                <option value="fresh">应届在校</option>
                <option value="second_war">二战脱产</option>
                <option value="working">在职备考</option>
              </select>
            </label>
            <label className="field">
              <span>本科院校</span>
              <input
                className="input"
                value={form.undergrad_school ?? ""}
                placeholder="如：南京理工大学"
                onChange={(e) => setForm({ ...form, undergrad_school: e.target.value })}
              />
            </label>
            <label className="field">
              <span>本科专业</span>
              <input
                className="input"
                value={form.undergrad_major ?? ""}
                placeholder="如：自动化"
                onChange={(e) => setForm({ ...form, undergrad_major: e.target.value })}
              />
            </label>
            <label className="field">
              <span>四级成绩</span>
              <input
                className="input num"
                type="number"
                value={form.cet4_score ?? ""}
                onChange={(e) =>
                  setForm({ ...form, cet4_score: e.target.value ? Number(e.target.value) : null })
                }
              />
            </label>
            <label className="field">
              <span>六级成绩</span>
              <input
                className="input num"
                type="number"
                value={form.cet6_score ?? ""}
                onChange={(e) =>
                  setForm({ ...form, cet6_score: e.target.value ? Number(e.target.value) : null })
                }
              />
            </label>
            <label className="field">
              <span>目标考季</span>
              <input
                className="input num"
                type="number"
                value={form.exam_cycle}
                onChange={(e) => setForm({ ...form, exam_cycle: Number(e.target.value) })}
              />
            </label>
            <label className="field">
              <span>初试日期</span>
              <input
                className="input"
                type="date"
                value={form.target_date ?? ""}
                onChange={(e) => setForm({ ...form, target_date: e.target.value })}
              />
            </label>
            <label className="field">
              <span>数学卷种</span>
              <select
                className="select"
                value={form.math_type}
                onChange={(e) => setForm({ ...form, math_type: e.target.value })}
              >
                <option value="math1">数学一</option>
                <option value="math2">数学二</option>
                <option value="math3">数学三</option>
                <option value="math396">396 经济类联考</option>
                <option value="math199">199 管理类联考</option>
                <option value="none">不考数学</option>
              </select>
            </label>
            <label className="field">
              <span>英语卷种</span>
              <select
                className="select"
                value={form.eng_type}
                onChange={(e) => setForm({ ...form, eng_type: e.target.value })}
              >
                <option value="eng1">英语一</option>
                <option value="eng2">英语二</option>
              </select>
            </label>
            <label className="field">
              <span>专业课模式</span>
              <select
                className="select"
                value={form.major_mode ?? "unified"}
                onChange={(e) => setForm({ ...form, major_mode: e.target.value })}
              >
                <option value="unified">全国统考（408/312/333等）</option>
                <option value="custom_stem">自命题理工计算</option>
                <option value="custom_humanities">自命题文史哲经管论述</option>
              </select>
            </label>
            <label className="field">
              <span>专业课代码</span>
              <input
                className="input"
                value={form.major_code ?? ""}
                placeholder="如：408"
                onChange={(e) => setForm({ ...form, major_code: e.target.value })}
              />
            </label>
            <label className="field">
              <span>每日可用时长（分钟）</span>
              <input
                className="input num"
                type="number"
                min={30}
                max={960}
                value={form.daily_minutes}
                onChange={(e) => setForm({ ...form, daily_minutes: Number(e.target.value) })}
              />
            </label>
            <label className="field">
              <span>黄金精力时段</span>
              <input
                className="input"
                value={form.golden_hours ?? ""}
                placeholder="如：08:30-11:30"
                onChange={(e) => setForm({ ...form, golden_hours: e.target.value })}
              />
            </label>
            <label className="field">
              <span>默认讲解风格</span>
              <select
                className="select"
                value={form.explanation_level ?? "intuitive"}
                onChange={(e) => setForm({ ...form, explanation_level: e.target.value })}
              >
                <option value="intuitive">先直觉后标准</option>
                <option value="standard">考纲标准推导</option>
                <option value="advanced">压轴拔高精析</option>
              </select>
            </label>
            <label className="field">
              <span>心态焦虑自评（1-5）</span>
              <select
                className="select"
                value={form.anxiety_level ?? 2}
                onChange={(e) => setForm({ ...form, anxiety_level: Number(e.target.value) })}
              >
                <option value={1}>1 - 平稳自信</option>
                <option value={2}>2 - 轻度紧张</option>
                <option value={3}>3 - 偶有焦虑</option>
                <option value={4}>4 - 明显压力</option>
                <option value={5}>5 - 急需疏导</option>
              </select>
            </label>
            <label className="field" style={{ justifyContent: "center" }}>
              <span>跨考标识</span>
              <span className="row" style={{ minHeight: 36 }}>
                <input
                  type="checkbox"
                  checked={Boolean(form.is_cross_exam)}
                  onChange={(e) => setForm({ ...form, is_cross_exam: e.target.checked })}
                />
                <span>跨专业备考（开启前置补底提示）</span>
              </span>
            </label>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="profile" id="targets" active={tab === "targets"}>
        <div className="stack">
          <FrameSection title="已锁定志愿目标（冲 / 稳 / 保）">
            {(form.target_schools ?? []).length === 0 ? (
              <Empty>暂无志愿目标，可在「择校与规划」中添加。</Empty>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>志愿档位</th>
                      <th>院校</th>
                      <th>专业代码</th>
                      <th>目标分</th>
                      <th>校准备注</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(form.target_schools ?? []).map((s, idx) => (
                      <tr key={s.id ?? idx}>
                        <td>
                          <Pill tone={s.tier === "reach" ? "warning" : s.tier === "safe" ? "success" : "primary"}>
                            {TIER_LABEL[s.tier] ?? s.tier}
                          </Pill>
                        </td>
                        <td>{s.school_name ?? s.school_code}</td>
                        <td className="num">{s.major_code}</td>
                        <td className="num">{s.target_score}</td>
                        <td className="small muted">{s.calibration_note || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </FrameSection>

          <FrameSection
            title="防囤积主线书单（每科 1 套教材 + 1 套习题）"
            actions={
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={saving}
                onClick={() => handleSaveProfile()}
              >
                <Save size={14} />
                保存书单
              </button>
            }
          >
            <div className="stack-sm">
              {BOOKLIST_SUBJECTS.map((sub) => (
                <div key={sub.key} className="booklist-row">
                  <strong>{sub.label}</strong>
                  <input
                    className="input"
                    placeholder="主线教材或讲义"
                    value={booklist[sub.key]?.textbook ?? ""}
                    onChange={(e) =>
                      setBooklist({
                        ...booklist,
                        [sub.key]: { ...booklist[sub.key], textbook: e.target.value },
                      })
                    }
                  />
                  <input
                    className="input"
                    placeholder="主线习题册"
                    value={booklist[sub.key]?.workbook ?? ""}
                    onChange={(e) =>
                      setBooklist({
                        ...booklist,
                        [sub.key]: { ...booklist[sub.key], workbook: e.target.value },
                      })
                    }
                  />
                </div>
              ))}
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="profile" id="modes" active={tab === "modes"}>
        <div className="stack">
          <FrameSection title="备考场景模式">
            <div className="scenario-grid">
              {SCENARIO_MODES.map((m) => {
                const active = (form.scenario_mode ?? "fresh_conflict") === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    className={`scenario-card${active ? " active" : ""}`}
                    onClick={() => handleSaveProfile({ scenario_mode: m.id })}
                  >
                    <div className="row-between">
                      <strong>{m.title}</strong>
                      {active ? <Pill tone="primary">当前</Pill> : null}
                    </div>
                    <div className="small muted" style={{ marginTop: 6 }}>
                      {m.detail}
                    </div>
                  </button>
                );
              })}
            </div>
          </FrameSection>

          <FrameSection
            title="可配置建议阈值（仅作提醒，不作硬阻断）"
            actions={
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={saving}
                onClick={handleSaveThresholds}
              >
                <Save size={14} />
                保存阈值
              </button>
            }
          >
            <div className="form-grid-3">
              <label className="field">
                <span>阶段考核参考分</span>
                <input
                  className="input num"
                  type="number"
                  value={thresholds.stage_gate_hint_score ?? 65}
                  onChange={(e) =>
                    setThresholds({ ...thresholds, stage_gate_hint_score: Number(e.target.value) })
                  }
                />
              </label>
              <label className="field">
                <span>数学选填止损（分钟）</span>
                <input
                  className="input num"
                  type="number"
                  value={stoploss.choice_fill ?? 5}
                  onChange={(e) =>
                    setThresholds({
                      ...thresholds,
                      math_stoploss_minutes: { ...stoploss, choice_fill: Number(e.target.value) },
                    })
                  }
                />
              </label>
              <label className="field">
                <span>数学解答止损（分钟）</span>
                <input
                  className="input num"
                  type="number"
                  value={stoploss.calculation ?? 15}
                  onChange={(e) =>
                    setThresholds({
                      ...thresholds,
                      math_stoploss_minutes: { ...stoploss, calculation: Number(e.target.value) },
                    })
                  }
                />
              </label>
              <label className="field">
                <span>英语单篇阅读参考（分钟）</span>
                <input
                  className="input num"
                  type="number"
                  value={thresholds.english_reading_pace_minutes ?? 20}
                  onChange={(e) =>
                    setThresholds({
                      ...thresholds,
                      english_reading_pace_minutes: Number(e.target.value),
                    })
                  }
                />
              </label>
              <label className="field">
                <span>规则晋升验证轮数</span>
                <input
                  className="input num"
                  type="number"
                  min={1}
                  max={10}
                  value={evo.trial_validation_rounds ?? 3}
                  onChange={(e) =>
                    setThresholds({
                      ...thresholds,
                      ukb_evolution: { ...evo, trial_validation_rounds: Number(e.target.value) },
                    })
                  }
                />
              </label>
              <label className="field">
                <span>日常打分权重：知识净增</span>
                <input
                  className="input num"
                  type="number"
                  value={weights.net_gain ?? 25}
                  onChange={(e) =>
                    setThresholds({
                      ...thresholds,
                      daily_score_weights: { ...weights, net_gain: Number(e.target.value) },
                    })
                  }
                />
              </label>
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="profile" id="backup" active={tab === "backup"}>
        <div className="grid-2">
          <FrameSection title="纸电导出与个人数据备份">
            <div className="stack-sm">
              <div className="row-between card-inner">
                <div>
                  <strong>全量学习数据备份</strong>
                  <div className="small muted">包含画像、目标院校、任务、复盘、错题与个人知识快照</div>
                </div>
                <a className="btn btn-primary btn-sm" href={exportDownloadUrl("/api/profile/export")} download>
                  <Download size={14} />
                  下载 JSON
                </a>
              </div>
              <div className="row-between card-inner">
                <div>
                  <strong>纸质错题自测卷</strong>
                  <div className="small muted">无答案做题卷与分页独立解析卷</div>
                </div>
                <div className="actions-row">
                  <a className="btn btn-primary btn-sm" href={exportDownloadUrl("/api/export/error-paper?format=docx")} download>
                    DOCX
                  </a>
                  <a className="btn btn-sm" href={exportDownloadUrl("/api/export/error-paper?format=html")} target="_blank" rel="noreferrer">
                    打印版
                  </a>
                </div>
              </div>
              <div className="row-between card-inner">
                <div>
                  <strong>口袋背诵卡包</strong>
                  <div className="small muted">熟词僻义、数学前提核查与政治定位词对照卡</div>
                </div>
                <div className="actions-row">
                  <a className="btn btn-primary btn-sm" href={exportDownloadUrl("/api/export/pocket-cards?format=docx")} download>
                    DOCX
                  </a>
                  <a className="btn btn-sm" href={exportDownloadUrl("/api/export/pocket-cards?format=html")} target="_blank" rel="noreferrer">
                    打印版
                  </a>
                </div>
              </div>
              <div className="card-inner stack-sm">
                <div className="row-between">
                  <strong>多账号与游客空间</strong>
                  <button type="button" className="btn btn-sm" onClick={createGuest}>
                    <UserPlus size={13} />
                    体验游客空间
                  </button>
                </div>
                <div className="row wrap">
                  <select className="select" value={getActiveUserId()} onChange={(e) => switchAccount(e.target.value)} style={{ flex: 1 }}>
                    {users.map((u) => (
                      <option key={u.user_id} value={u.user_id}>
                        {u.display_name || u.username}（{u.user_id}）
                      </option>
                    ))}
                  </select>
                  <input className="input" placeholder="新本地账号名" value={newUserName} onChange={(e) => setNewUserName(e.target.value)} style={{ width: 150 }} />
                  <button type="button" className="btn btn-sm" onClick={registerLocal}>注册</button>
                </div>
              </div>
              <div className="row small muted">
                <ShieldCheck size={14} />
                <span>学习资产仅保存在当前本地账号空间，多用户隔离互不干扰。</span>
              </div>
            </div>
          </FrameSection>

          <FrameSection title="提建议与问题反馈">
            <div className="stack-sm">
              <label className="field">
                <span>反馈类型</span>
                <select className="select" value={fbCat} onChange={(e) => setFbCat(e.target.value)}>
                  <option value="feature">功能建议</option>
                  <option value="bug">问题反馈</option>
                  <option value="content">题库或解析纠错</option>
                </select>
              </label>
              <label className="field">
                <span>详细描述</span>
                <textarea
                  className="textarea"
                  rows={4}
                  placeholder="写下你的使用痛点或期望补充的模块"
                  value={fbText}
                  onChange={(e) => setFbText(e.target.value)}
                />
              </label>
              <label className="field">
                <span>联系方式（选填）</span>
                <input
                  className="input"
                  value={fbContact}
                  onChange={(e) => setFbContact(e.target.value)}
                />
              </label>
              <div className="actions-row">
                <button type="button" className="btn btn-primary" disabled={saving} onClick={handleFeedback}>
                  <Send size={14} />
                  提交反馈
                </button>
              </div>
            </div>
          </FrameSection>
        </div>
      </TabPanel>
    </div>
  );
}
