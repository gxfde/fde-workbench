import { useEffect, useMemo, useState, type FormEvent } from "react"

/**
 * 创业者（拉单）仿真沙盘（goal-trydemo R1）。
 *
 * 纪律（任务书 goal-trydemo-体验页仿真沙盘-任务书-v1.md）：
 *
 * 1. **纯前端确定性交互、零网络请求、零 LLM 消耗**——本文件不得出现
 *    fetch / XMLHttpRequest / EventSource / WebSocket；不引任何 `/api/`。
 * 2. **金额只引 ADR-011 既有口径**——平台 30% ＋ 池 70%，池内拉单 30 份
 *    （＝T×21%）、交付 50 份（＝T×35%）。**不自编比例、不新增报价数字**；
 *    所有计算结果必须带「示例口径」标注，不构成收益承诺。
 * 3. **「示例演示」角标逐处在场**——状态、金额、门禁文案一律带示例字样，
 *    不得呈现为真实业务留痕。
 * 4. **不承诺结果**——不出现「保证成交 / 必定涨粉 / 月入」类话术；
 *    保护期与收益一律写成「示例口径 · 以实际签约回款为准」。
 */

/** 拉单席位份额（T 的百分比）——ADR-011 §3.2 池内 30/100 份。 */
const LEAD_SHARE_RATE = 0.21
/** 交付席位份额（T 的百分比）——ADR-011 §3.2 池内 50/100 份。 */
const DELIVERY_SHARE_RATE = 0.35
/** 保护期天数——归属保护期 30 天（到期前可申请续期）。 */
const PROTECTION_DAYS = 30

type WizardStep = 1 | 2 | 3 | 4 | 5

const STEP_LABELS: Record<WizardStep, string> = {
  1: "报备商机",
  2: "受理与保护期",
  3: "确权流转",
  4: "收益测算",
  5: "注册转化",
}

/** 报备商机表单初始值（与既有体验页草稿键位保持一致）。 */
const DEFAULT_INDUSTRY = "机械制造 / 外贸工厂"
const DEFAULT_PAIN = "获客难"

const PAIN_OPTIONS: { key: string; label: string; scene: string; duration: string }[] = [
  { key: "获客难", label: "获客难", scene: "AI 获客线索清洗与破冰工作流（一期试点）", duration: "约 2 周" },
  { key: "客服忙", label: "客服忙", scene: "AI 智能客服与工单分流（一期试点）", duration: "约 2 周" },
  { key: "资料乱", label: "资料乱", scene: "企业内部知识库搭建（一期试点）", duration: "约 2–3 周" },
  { key: "官网没流量", label: "官网没流量", scene: "官网 GEO / AI 搜索可见度优化（一期试点）", duration: "约 1–2 周" },
]

/** 10 分钟老板访谈卡（4 句大白话，与既有体验页一致）。 */
const INTERVIEW_QUESTIONS = [
  "1. 老板，咱们现在最耗人手、最容易出错的一块活是什么？（获客 / 客服 / 查资料 / 报价）",
  "2. 这块活现在几个人在做？如果能省下一半时间，最想先解决哪一步？",
  "3. 咱们现有的资料（产品表、聊天记录、制度文档）大概放在哪里？方便整理吗？",
  "4. 如果两周内先做出一个能直接用起来的小成品，您最看重哪个结果？",
]

/** 确权三步节点（文案与既有体验页一致：企业确认 → 平台确权 → 设定保护期）。 */
const CONFIRM_NODES = [
  { key: "enterprise", label: "企业确认", detail: "对方老板口头确认「这个先做试点」——报备单同步生成待确认状态。" },
  { key: "platform", label: "平台确权", detail: "平台核对归属链：报备人、时间线、席位资格三项一致后确权。" },
  { key: "protection", label: "保护期生效", detail: `确权起算 ${PROTECTION_DAYS} 天归属保护期，到期前可申请续期。` },
]

/** 合同额滑杆档位（万元）——区间取标准单示例口径的上下沿，不承诺成交额。 */
const CONTRACT_STEPS = [5, 8, 12, 15, 20, 25, 30, 40, 50]

function formatYuan(value: number): string {
  return `¥${Math.round(value).toLocaleString("zh-CN")}`
}

/**
 * 分账测算（ADR-011 §3.2 算式）。
 *
 * T ＝ 该项目里程碑实收回款；平台 T×30%；池 T×70%；池内拉单 30 份
 * （＝T×21%）、交付 50 份（＝T×35%）。此处只演示「若按标准单回款额测算」，
 * **不是收益承诺**，页面已标注示例口径。
 */
function calcSplit(total: number): { platform: number; lead: number; delivery: number } {
  return {
    platform: total * 0.3,
    lead: total * LEAD_SHARE_RATE,
    delivery: total * DELIVERY_SHARE_RATE,
  }
}

export type TryFounderWizardProps = {
  /** 终点「去注册」时写回的草稿（由壳层提供，保证键位唯一）。 */
  onDraftReady?: (draft: { industry: string; pain: string; note: string }) => void
}

export function TryFounderWizard({ onDraftReady }: TryFounderWizardProps) {
  const [step, setStep] = useState<WizardStep>(1)
  const [industry, setIndustry] = useState(DEFAULT_INDUSTRY)
  const [pain, setPain] = useState(DEFAULT_PAIN)
  const [note, setNote] = useState("")
  const [confirmedNodes, setConfirmedNodes] = useState<string[]>([])
  const [contractWan, setContractWan] = useState(12)
  const [protectionStartedAt, setProtectionStartedAt] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())

  const selectedPain = useMemo(
    () => PAIN_OPTIONS.find((item) => item.key === pain) ?? PAIN_OPTIONS[0],
    [pain],
  )

  /** 保护期倒计时（本地时间起算，纯展示，不落库不请求）。 */
  const daysLeft = useMemo(() => {
    if (protectionStartedAt === null) return PROTECTION_DAYS
    const elapsedMs = Math.max(0, now - protectionStartedAt)
    const elapsedDays = Math.floor(elapsedMs / 86400000)
    return Math.max(0, PROTECTION_DAYS - elapsedDays)
  }, [protectionStartedAt, now])

  const split = useMemo(() => calcSplit(contractWan * 10000), [contractWan])

  // 保护期倒计时的本地时钟（仅驱动展示；纯本地、无请求）。
  useEffect(() => {
    if (protectionStartedAt === null) return
    const timer = window.setInterval(() => setNow(Date.now()), 30000)
    return () => window.clearInterval(timer)
  }, [protectionStartedAt])

  function submitLead(event: FormEvent): void {
    event.preventDefault()
    setStep(2)
  }

  function advanceConfirm(): void {
    const next = CONFIRM_NODES.find((node) => !confirmedNodes.includes(node.key))
    if (!next) return
    setConfirmedNodes((prev) => [...prev, next.key])
    if (next.key === "protection") {
      setProtectionStartedAt(Date.now())
      setStep(4)
      return
    }
  }

  function goRegister(): void {
    onDraftReady?.({ industry: industry.trim(), pain, note: note.trim() })
  }

  const confirmDone = confirmedNodes.length >= CONFIRM_NODES.length

  return (
    <div className="try-sandbox" role="tabpanel" aria-label="创业者仿真沙盘">
      {/* 步骤条 */}
      <ol className="try-stepper" aria-label="沙盘步骤">
        {(Object.keys(STEP_LABELS) as unknown as string[]).map((raw) => {
          const index = Number(raw) as WizardStep
          const state = index < step ? "done" : index === step ? "current" : "todo"
          return (
            <li key={raw} className={`try-step try-step-${state}`} aria-current={index === step ? "step" : undefined}>
              <span className="try-step-index">{index}</span>
              <span className="try-step-label">{STEP_LABELS[index]}</span>
            </li>
          )
        })}
      </ol>

      {/* 第 1 步：报备商机 */}
      {step === 1 ? (
        <article className="card try-sandbox-card">
          <p className="eyebrow">示例演示 · 步骤 1 / 5 · 报备商机</p>
          <h2>先报备一个商机，锁住 30 天归属</h2>
          <p className="supporting-copy">
            填一个你想试的客户（支持用代号，全程不落库、不外发）。下面每一步都是<strong>仿真演示</strong>，
            走完后你会看到一份和真实工作台同构的报备单与分账测算。
          </p>
          <form onSubmit={submitLead} className="extension-stack">
            <label className="field">
              <span>客户行业或代号（示例演示）</span>
              <input value={industry} onChange={(event) => setIndustry(event.target.value)} required />
            </label>
            <label className="field">
              <span>老板最头疼的问题</span>
              <select value={pain} onChange={(event) => setPain(event.target.value)}>
                {PAIN_OPTIONS.map((item) => (
                  <option key={item.key} value={item.key}>{item.label}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>补充口述要点（可选）</span>
              <input
                value={note}
                onChange={(event) => setNote(event.target.value)}
                placeholder="例如：有 5 个外贸业务员，每天回复询盘太慢"
              />
            </label>
            <div className="form-actions">
              <button type="submit" className="primary-button">提交报备单（仿真演示）</button>
            </div>
          </form>

          <section className="try-toolkit" aria-label="破冰工具箱">
            <h3>带上这三样去见老板</h3>
            <ul>
              <li>
                <strong>30 秒破冰体检报告：</strong>
                直接发一份同行业脱敏体检示例做破冰由头——
                <a href="#diagnostics/sample">查看示范体检报告</a>
              </li>
              <li>
                <strong>进厂傻瓜问卷：</strong>
                现场照着 5 道大白话选择题勾选，2 分钟出痛点初诊与推荐试点场景——
                <a href="https://diag.fde18.com/#diagnostics" target="_blank" rel="noopener noreferrer">打开傻瓜式痛点问卷</a>
              </li>
              <li>
                <strong>10 分钟老板访谈卡：</strong>
                照着下面 4 句大白话聊完，就能填出上面的报备单。
              </li>
            </ul>
            <ol className="try-interview-questions">
              {INTERVIEW_QUESTIONS.map((question) => (
                <li key={question}>{question}</li>
              ))}
            </ol>
            <p className="supporting-copy">
              可直接照发的微信开场白：「王总，刚整理了一份咱们同行业的 AI 落地体检示例，列出 3 个不用大动现有系统、两周就能试跑的减负切入点，发您看 2 分钟参考？」
            </p>
          </section>
        </article>
      ) : null}

      {/* 第 2 步：受理与保护期 */}
      {step === 2 ? (
        <article className="card try-sandbox-card">
          <p className="eyebrow">示例演示 · 步骤 2 / 5 · 受理与保护期</p>
          <h2>报备单已受理（示例演示）</h2>
          <div className="notice" role="status">
            <p>
              <strong>【示例演示】报备单 FDE-DEMO-0001</strong> · 客户 {industry} · 痛点 {selectedPain.label}
            </p>
            <p>
              <strong>推荐一期试点包：</strong>{selectedPain.scene}（参考工期 {selectedPain.duration}）
            </p>
            <p>
              <strong>归属保护期（示例口径）：</strong>确权后自保护期设定起算 {PROTECTION_DAYS} 天，
              期内成交均计入你的报备归属；剩余 <strong>{daysLeft} 天</strong>（本地演示倒计时）。
            </p>
            {note.trim() ? <p><strong>现场补充记录：</strong>{note.trim()}</p> : null}
          </div>
          <div className="form-actions">
            <button type="button" className="primary-button" onClick={() => setStep(3)}>
              继续：看确权流转
            </button>
          </div>
        </article>
      ) : null}

      {/* 第 3 步：确权流转 */}
      {step === 3 ? (
        <article className="card try-sandbox-card">
          <p className="eyebrow">示例演示 · 步骤 3 / 5 · 确权流转</p>
          <h2>三步确权，节点逐个点亮</h2>
          <p className="supporting-copy">
            每点一次推进一个节点（仿真演示，无真实流转、无等待）。
          </p>
          <ol className="try-confirm-chain">
            {CONFIRM_NODES.map((node, index) => {
              const done = confirmedNodes.includes(node.key)
              return (
                <li key={node.key} className={done ? "try-node-done" : "try-node-todo"}>
                  <span className="try-node-title">
                    <span className="badge">{done ? "已确认" : "待确认"}</span>
                    <strong>{node.label}</strong>
                  </span>
                  <span className="try-node-detail">{node.detail}</span>
                  {index === confirmedNodes.length && !confirmDone ? (
                    <span className="try-node-action">
                      <button type="button" className="secondary-button" onClick={advanceConfirm}>
                        确认「{node.label}」（示例）
                      </button>
                    </span>
                  ) : null}
                </li>
              )
            })}
          </ol>
          {confirmDone ? (
            <div className="form-actions">
              <button type="button" className="primary-button" onClick={() => setStep(4)}>
                继续：看分账测算
              </button>
            </div>
          ) : null}
        </article>
      ) : null}

      {/* 第 4 步：收益测算 */}
      {step === 4 ? (
        <article className="card try-sandbox-card">
          <p className="eyebrow">示例演示 · 步骤 4 / 5 · 分账测算</p>
          <h2>这一单大致怎么分（示例口径）</h2>
          <p className="supporting-copy">
            测算口径取 ADR-011 分账裁决单：平台 30% ＋ 池 70%，池内拉单 30 份、交付 50 份。
            下列金额<strong>仅按你选的标准单回款额测算</strong>，不是收益承诺，实际以签约回款与结算单为准。
          </p>
          <label className="field">
            <span>该项目的里程碑实收回款（万元）· 示例口径</span>
            <select
              value={contractWan}
              onChange={(event) => setContractWan(Number(event.target.value))}
            >
              {CONTRACT_STEPS.map((wan) => (
                <option key={wan} value={wan}>{wan} 万元</option>
              ))}
            </select>
          </label>
          <div className="notice" role="status">
            <p>
              <strong>【示例口径】</strong>T ＝ {formatYuan(contractWan * 10000)} 时：
            </p>
            <ul>
              <li><strong>平台 30%</strong>：{formatYuan(split.platform)}</li>
              <li><strong>拉单方（你）21%</strong>：<strong>{formatYuan(split.lead)}</strong></li>
              <li><strong>交付方 35%</strong>：{formatYuan(split.delivery)}</li>
            </ul>
            <p>
              <strong>口径说明：</strong>市县／省级服务商各 7%，空缺份额沉淀平台；
              实际分账另受席位费、归属确权与结算单约束。<strong>本页不构成收益承诺</strong>。
            </p>
          </div>
          <div className="form-actions">
            <button type="button" className="primary-button" onClick={() => setStep(5)}>
              继续：去注册锁定这个商机
            </button>
          </div>
        </article>
      ) : null}

      {/* 第 5 步：注册转化 */}
      {step === 5 ? (
        <article className="card try-sandbox-card">
          <p className="eyebrow">示例演示 · 步骤 5 / 5 · 注册转化</p>
          <h2>注册后，这个商机就是你的</h2>
          <div className="notice" role="status">
            <p>
              <strong>【示例演示】注册后你会得到：</strong>
            </p>
            <ul>
              <li>报备单正式入库（带 30 天归属保护期，到期前可申请续期）</li>
              <li>席位开通后可提交报备、谈单、签约、回款，按里程碑触发结算</li>
              <li>平台配齐标准化诊断、方案与经认证的交付工程师，你专注维护老板信任</li>
            </ul>
            <p>
              <strong>当前演练内容：</strong>{industry} · {selectedPain.label}
              {note.trim() ? ` · ${note.trim()}` : ""}
            </p>
            <p className="supporting-copy">
              注册后这段演练内容会带进注册页，注册完成即可在工作台直接报备锁客。
            </p>
          </div>
          <div className="form-actions">
            <a className="primary-button" href="#register?entry=founder" onClick={goRegister}>
              带草稿去注册（去注册）
            </a>
            <button type="button" className="secondary-button" onClick={() => setStep(1)}>
              重新演练一遍
            </button>
          </div>
        </article>
      ) : null}
    </div>
  )
}
