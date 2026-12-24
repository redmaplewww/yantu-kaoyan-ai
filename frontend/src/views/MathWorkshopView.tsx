import { useState } from "react";
import { api } from "../api";
import { useResource } from "../useResource";
import {
  Disclosure,
  Empty,
  ErrorNotice,
  FormulaBlock,
  FrameSection,
  Loading,
  ModalDialog,
  Pill,
  SegmentedControl,
  StrikeDots,
  TabPanel,
  Tabs,
  TutorActionButton,
} from "../components/ui";

const MATH_SCOPE_OPTIONS = [
  { id: "math1", label: "数一" },
  { id: "math2", label: "数二" },
  { id: "math3", label: "数三" },
  { id: "math396", label: "396" },
  { id: "math199", label: "199" },
];

const MATH_SUB_TABS = [
  { id: "explain", label: "分层知识点讲解" },
  { id: "errors", label: "错题收集与断点诊所" },
  { id: "variants", label: "针对性三阶变式" },
  { id: "feynman", label: "费曼讲题与追问台" },
  { id: "radar", label: "考纲查漏补缺雷达" },
  { id: "calc", label: "计算力特训与资料导出" },
];

const STATE_LABEL: Record<string, string> = {
  mastered: "已掌握",
  learning: "巩固中",
  degraded: "待抢修",
  unseen: "未开始",
};

export default function MathWorkshopView() {
  const [scope, setScope] = useState("math2");
  const [tab, setTab] = useState("errors");
  const [explainTier, setExplainTier] = useState("intuitive");
  const [errOpen, setErrOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [stem, setStem] = useState("");
  const [wrongStep, setWrongStep] = useState("");
  const [feynmanText, setFeynmanText] = useState("");
  const [notice, setNotice] = useState("");

  const { data, loading, error, reload } = useResource<Record<string, any>>(
    () => api.get(`/api/math/workspace?math_type=${encodeURIComponent(scope)}`),
    [scope],
  );

  const submitError = async () => {
    if (!stem.trim()) return;
    try {
      await api.post("/api/math/errors", {
        subject: scope,
        stem_md: stem.trim(),
        user_wrong_process: wrongStep.trim(),
      });
      setStem("");
      setWrongStep("");
      setErrOpen(false);
      setNotice("错题已收录并触发错因归类");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "录入失败");
    }
  };

  const submitDrill = async (drillId: string, correct: boolean) => {
    try {
      await api.post("/api/math/drills/submit", { drill_id: drillId, is_correct: correct });
      setNotice(correct ? "已答对，变式出狱进度 +1" : "已记错，将在复习周期内重新推送");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  const submitFeynman = async () => {
    if (!feynmanText.trim()) return;
    try {
      await api.post("/api/math/feynman/submit", {
        node_id: data?.nodes?.[0]?.node_id ?? "MATH2-LIM-02",
        mode: "concept",
        transcript: feynmanText.trim(),
      });
      setFeynmanText("");
      setNotice("费曼讲解已记录评分");
      reload();
    } catch (e: any) {
      setNotice(e?.message || "提交失败");
    }
  };

  if (loading && !data) return <Loading label="正在加载数学工坊…" />;
  if (error && !data) return <ErrorNotice message={error} onRetry={reload} />;

  const nodes: any[] = data?.nodes ?? [];
  const errors: any[] = data?.errors ?? [];
  const drills: any[] = data?.drills ?? errors.flatMap((e) => e.drills ?? []);
  const feynmanLogs: any[] = data?.feynman_sessions ?? [];

  return (
    <div className="view">
      <div className="view-head">
        <h2>数学工坊</h2>
        <div className="actions-row">
          <SegmentedControl
            options={MATH_SCOPE_OPTIONS}
            value={scope}
            onChange={setScope}
            label="数学卷种"
          />
          <button type="button" className="btn btn-primary btn-sm" onClick={() => setErrOpen(true)}>
            录入错题
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setExportOpen(true)}>
            导出错题卷
          </button>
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

      <Tabs idPrefix="math-sub" tabs={MATH_SUB_TABS} value={tab} onChange={setTab} label="数学工坊模块" />

      <TabPanel idPrefix="math-sub" id="explain" active={tab === "explain"}>
        <FrameSection
          title="分层知识点讲解"
          actions={
            <SegmentedControl
              options={[
                { id: "intuitive", label: "小白直觉" },
                { id: "standard", label: "考纲标准" },
                { id: "advanced", label: "压轴拔高" },
              ]}
              value={explainTier}
              onChange={setExplainTier}
              label="讲解深度"
            />
          }
        >
          <div className="stack">
            <FormulaBlock latex="\lim_{x\to 0}\frac{e^x - 1 - x - ax^2}{x^3} = b" />
            <div className="card-inner is-subtle">
              <strong>
                {explainTier === "intuitive"
                  ? "几何与直觉图像"
                  : explainTier === "standard"
                    ? "严格推导与前提核查"
                    : "通法与巧法边界对比"}
              </strong>
              <p className="small muted" style={{ marginTop: 6 }}>
                {explainTier === "intuitive"
                  ? "泰勒展开就是用多项式去贴合曲线，低阶项如果没抵消干净，除以高阶 x³ 一定会炸到无穷大。"
                  : explainTier === "standard"
                    ? "将 e^x 展开至 x³ 项并逐项比较系数，先令 x² 系数 1/2 - a = 0 得 a = 1/2，再读出 b = 1/6。"
                    : "对比洛必达与泰勒适用边界，若分子含三角复合且高阶导繁琐，优先局部线性化或泰勒通法。"}
              </p>
            </div>
            <div>
              <TutorActionButton
                role="math_tutor"
                domain={scope}
                prompt="请对比这道含参极限的通法与选填巧法，并标出各自陷阱。"
                label="问一题多解"
                variant="primary"
              />
            </div>
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="errors" active={tab === "errors"}>
        {errors.length === 0 ? (
          <Empty>暂无错题，点击右上角「录入错题」开始诊断。</Empty>
        ) : (
          <div className="stack-sm">
            {errors.map((err) => (
              <article key={err.error_id} className="error-card">
                <div className="row-between wrap">
                  <div className="row">
                    <span className="tag">{err.node_id ?? scope}</span>
                    {err.status === "graduated" ? <Pill tone="success">已毕业</Pill> : null}
                  </div>
                  <StrikeDots passed={Number(err.strike_pass_count ?? 0)} total={3} label="出狱" />
                </div>
                <div className="error-stem">{err.stem_md}</div>
                {err.user_wrong_process ? (
                  <div className="small muted">错误草稿：{err.user_wrong_process}</div>
                ) : null}
                {err.breakpoint_diagnosis ? (
                  <div className="breakpoint-callout">
                    <strong>断点诊断：</strong>
                    {err.breakpoint_diagnosis}
                  </div>
                ) : null}
                <Disclosure summary="查看分步提示与标准解析">
                  <div className="small">{err.correct_solution_md || "待补充解析"}</div>
                </Disclosure>
              </article>
            ))}
          </div>
        )}
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="variants" active={tab === "variants"}>
        <FrameSection title="针对性三阶变式题">
          {drills.length === 0 ? (
            <Empty>暂未生成变式题，可在错题本中唤起 AI 出题。</Empty>
          ) : (
            <div className="stack-sm">
              {drills.map((d: any) => (
                <div key={d.drill_id} className="card-inner stack-sm">
                  <div className="row-between">
                    <Pill tone={d.tier === "L3" ? "danger" : d.tier === "L2" ? "warning" : "primary"}>
                      {d.tier}
                    </Pill>
                    <span className="small muted">{d.user_result || "待作答"}</span>
                  </div>
                  <div className="small">{d.question_md}</div>
                  <div className="actions-row">
                    <button
                      type="button"
                      className="btn btn-success btn-sm"
                      onClick={() => submitDrill(d.drill_id, true)}
                    >
                      独立做对
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => submitDrill(d.drill_id, false)}
                    >
                      卡住 / 做错
                    </button>
                  </div>
                  <Disclosure summary="查看答案与解析">
                    <div className="small">
                      {d.answer_md} · {d.analysis_md}
                    </div>
                  </Disclosure>
                </div>
              ))}
            </div>
          )}
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="feynman" active={tab === "feynman"}>
        <FrameSection
          title="费曼讲题与较真追问台"
          actions={
            <TutorActionButton
              role="feynman_coach"
              domain={scope}
              blind_preset="feynman_challenger"
              prompt="请扮演较真学生，就罗尔定理闭区间连续这个前提向我提出一个反例追问。"
              label="触发反例追问"
              variant="primary"
            />
          }
        >
          <div className="stack-sm">
            <textarea
              className="textarea"
              rows={4}
              placeholder="用自己的话讲清概念、前提与反例"
              value={feynmanText}
              onChange={(e) => setFeynmanText(e.target.value)}
            />
            <div>
              <button type="button" className="btn btn-primary" onClick={submitFeynman}>
                提交费曼讲解
              </button>
            </div>
            {feynmanLogs.map((log: any, idx: number) => (
              <div key={log.id ?? idx} className="card-inner is-subtle small stack-sm">
                <div>
                  <strong>讲解记录：</strong>
                  {log.transcript}
                </div>
                {log.challenger_question ? (
                  <div className="breakpoint-callout">追问：{log.challenger_question}</div>
                ) : null}
              </div>
            ))}
          </div>
        </FrameSection>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="radar" active={tab === "radar"}>
        <div className="stack">
          <FrameSection title="考纲掌握度热力矩阵">
            {nodes.length === 0 ? (
              <Empty>暂无考纲节点。</Empty>
            ) : (
              <div className="heat-grid">
                {nodes.map((n) => (
                  <div key={n.node_id} className={`heat-node state-${n.state ?? "unseen"}`}>
                    <div className="tiny muted">{n.chapter_title}</div>
                    <div className="heat-node-title">{n.node_title}</div>
                    <div className="heat-node-meta">
                      <span>{STATE_LABEL[n.state] ?? n.state}</span>
                      <span>{Math.round((n.accuracy_rate ?? 0) * 100)}%</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </FrameSection>

          <FrameSection title="考纲查漏明细表">
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>章节</th>
                    <th>考点</th>
                    <th>权重</th>
                    <th>掌握态</th>
                    <th className="num">正确率</th>
                  </tr>
                </thead>
                <tbody>
                  {nodes.map((n) => (
                    <tr key={n.node_id}>
                      <td className="small muted">{n.chapter_title}</td>
                      <td>{n.node_title}</td>
                      <td>{"★".repeat(Math.max(1, n.weight_stars ?? 2))}</td>
                      <td>
                        <Pill
                          tone={
                            n.state === "mastered"
                              ? "success"
                              : n.state === "degraded"
                                ? "danger"
                                : "warning"
                          }
                        >
                          {STATE_LABEL[n.state] ?? n.state}
                        </Pill>
                      </td>
                      <td className="num">{Math.round((n.accuracy_rate ?? 0) * 100)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <TabPanel idPrefix="math-sub" id="calc" active={tab === "calc"}>
        <div className="grid-2">
          <FrameSection title="每日 10 分钟计算力热身">
            <div className="stack-sm">
              <FormulaBlock latex="\int x\,e^{2x}\,dx" />
              <FormulaBlock latex="A = [[2,1],[1,2]] \quad \text{求特征值}" />
              <FormulaBlock latex="z = \ln(x^2+y^2) \quad \text{求 } \partial z / \partial x" />
            </div>
          </FrameSection>
          <FrameSection title="纸质资料导出">
            <div className="stack-sm">
              <div className="card-inner is-subtle small muted">
                支持导出无答案错题自测卷、公式二级结论口袋卡与常见反例集。
              </div>
              <div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => setExportOpen(true)}
                >
                  配置导出选项
                </button>
              </div>
            </div>
          </FrameSection>
        </div>
      </TabPanel>

      <ModalDialog
        open={errOpen}
        onClose={() => setErrOpen(false)}
        title="录入数学错题"
        actions={
          <>
            <button type="button" className="btn" onClick={() => setErrOpen(false)}>取消</button>
            <button type="button" className="btn btn-primary" onClick={submitError}>保存</button>
          </>
        }
      >
        <div className="stack-sm">
          <label className="field"><span>题干</span><textarea className="textarea" rows={3} value={stem} onChange={(e) => setStem(e.target.value)} /></label>
          <label className="field"><span>我的错误步骤</span><textarea className="textarea" rows={3} value={wrongStep} onChange={(e) => setWrongStep(e.target.value)} /></label>
        </div>
      </ModalDialog>

      <ModalDialog
        open={exportOpen}
        onClose={() => setExportOpen(false)}
        title="导出纸质错题卷"
        actions={
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              setExportOpen(false);
              setNotice("导出配置已记录");
            }}
          >
            确定
          </button>
        }
      >
        <div className="stack-sm small">
          <label className="row"><input type="checkbox" defaultChecked />生成无答案做题版（预留草稿空白）</label>
          <label className="row"><input type="checkbox" defaultChecked />附带独立错因解析版</label>
          <label className="row"><input type="checkbox" />同时打包高频公式口袋卡</label>
        </div>
      </ModalDialog>
    </div>
  );
}
