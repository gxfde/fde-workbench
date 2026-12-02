import { useState, type FormEvent } from "react"

export type TryRole = "founder" | "deliverer" | "partner"

interface PublicRoleTryPageProps {
  initialRole?: TryRole
}

interface DeliveryDemoOrder {
  id: string
  title: string
  payout: string
  duration: string
  summary: string
  deliverables: string[]
}

const DELIVERY_DEMO_ORDERS: DeliveryDemoOrder[] = [
  {
    id: "ai-acquisition",
    title: "AI 获客自动化落地",
    payout: "¥19,250",
    duration: "约 2–3 周",
    summary: "帮中小企业搭建线索采集、自动初筛与破冰话术工作流，直接提升有效商机转化。",
    deliverables: ["目标客户画像与线索筛选规则", "AI 破冰话术与跟进模板库", "上线运行记录与操作手册"],
  },
  {
    id: "ai-service",
    title: "AI 智能客服与工单分流",
    payout: "¥19,250",
    duration: "约 2 周",
    summary: "接入企业常见问答与售后规则，7×24 小时自动应答并把复杂问题准确转人工。",
    deliverables: ["高频问答知识清单与拒答边界", "客服机器人配置与人工兜底流程", "试运行对话质检验收表"],
  },
  {
    id: "kb-build",
    title: "企业内部知识库搭建",
    payout: "¥19,250",
    duration: "约 2–3 周",
    summary: "把散落在微信群、表格和老员工脑子里的制度、报价与案例整理成可检索知识库。",
    deliverables: ["知识分类目录与权限矩阵", "首批核心业务文档结构化入库", "员工检索培训与维护规范"],
  },
  {
    id: "geo-opt",
    title: "官网 GEO / AI 搜索可见度优化",
    payout: "¥19,250",
    duration: "约 1–2 周",
    summary: "重构企业官网结构化信息与核心产品页，让客户在主流 AI 问答中能直接找到并推荐企业。",
    deliverables: ["官网可见度诊断与改造清单", "核心产品页结构化内容重写", "上线复测对比报告"],
  },
]

const INTERVIEW_QUESTIONS = [
  "1. 老板，咱们现在最耗人手、最容易出错的一块活是什么？（获客 / 客服 / 查资料 / 报价）",
  "2. 这块活现在几个人在做？如果能省下一半时间，最想先解决哪一步？",
  "3. 咱们现有的资料（产品表、聊天记录、制度文档）大概放在哪里？方便整理吗？",
  "4. 如果两周内先做出一个能直接用起来的小成品，您最看重哪个结果？",
]

const PAIN_RECOMMENDATIONS: Record<string, { scene: string; pitch: string; nextStep: string }> = {
  获客难: {
    scene: "AI 获客自动化 / 官网 GEO 优化",
    pitch: "先用 30 秒体检报告帮老板看到获客漏斗缺口，再切入标准交付包快速见效。",
    nextStep: "把客户代号与痛点报备入库锁定归属，平台匹配交付工程师出方案。",
  },
  客服忙: {
    scene: "AI 智能客服与工单分流",
    pitch: "把重复咨询交给 AI 7×24 应答，老客服只处理高价值成交与复杂售后。",
    nextStep: "收集 20 条高频客户问答作为首批语料，报备锁客后进入标准交付。",
  },
  资料乱: {
    scene: "企业内部知识库搭建",
    pitch: "把老员工经验、产品参数与报价单统一沉淀，新人 3 天上手不求人。",
    nextStep: "梳理 3 类最常用业务文档目录，报备锁客后由交付工程师协助建库。",
  },
  官网没流量: {
    scene: "官网 GEO / AI 搜索可见度优化",
    pitch: "客户现在直接问 AI 找供应商，先把官网改造成 AI 读得懂、愿意推荐的结构。",
    nextStep: "先发一份示例体检报告破冰，约老板 10 分钟确认主推产品线。",
  },
}

/**
 * 免登录公开面：角色体验中心（路线 B 批次 1）。
 *
 * 严格守则：
 * 1. 纯前端确定性交互，零网络请求、零 LLM 消耗、零 URL 抓取（守 D-2 与防 SSRF）。
 * 2. 对外只报 ADR-011 标准单金额（拉单 ¥11,550、交付 ¥19,250），不报百分比。
 * 3. 显式带「示例演示」角标；转化动作跳转四入口统一注册页并预选对应角色 Tab。
 */
export function PublicRoleTryPage({ initialRole = "founder" }: PublicRoleTryPageProps) {
  const [role, setRole] = useState<TryRole>(initialRole)
  const [selectedOrderId, setSelectedOrderId] = useState<string>(DELIVERY_DEMO_ORDERS[0].id)
  const [showDocPreview, setShowDocPreview] = useState(false)

  // 创业者卡片 4：本地确定性自填演练（零请求、零落库）
  const [demoIndustry, setDemoIndustry] = useState("机械制造 / 外贸工厂")
  const [demoPain, setDemoPain] = useState("获客难")
  const [demoNote, setDemoNote] = useState("")
  const [demoGenerated, setDemoGenerated] = useState(false)

  const selectedOrder =
    DELIVERY_DEMO_ORDERS.find((item) => item.id === selectedOrderId) ?? DELIVERY_DEMO_ORDERS[0]
  const recommendation = PAIN_RECOMMENDATIONS[demoPain] ?? PAIN_RECOMMENDATIONS["获客难"]

  function switchRole(next: TryRole): void {
    setRole(next)
    window.location.hash = `#try/${next}`
  }

  function handleDemoSubmit(event: FormEvent): void {
    event.preventDefault()
    setDemoGenerated(true)
  }

  return (
    <section className="page public-role-try-page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">示例演示 · 免登录体验中心</p>
          <h1>先体验再注册，3 分钟看懂怎么用</h1>
          <p>
            无需注册即可先按角色体验核心工作闭环；以下金额与案例均为标准单示例演示，满意后再注册锁定你的专属账号。
          </p>
        </div>
        <div className="form-actions">
          <a className="secondary-button" href="#projects">返回登录</a>
          <a className="primary-button" href={`#register?entry=${role}`}>立即注册</a>
        </div>
      </header>

      <div className="tab-bar" role="tablist" aria-label="选择体验角色">
        <button
          type="button"
          role="tab"
          aria-selected={role === "founder"}
          className={role === "founder" ? "primary-button" : "secondary-button"}
          onClick={() => switchRole("founder")}
        >
          我是创业者（拉单）
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={role === "deliverer"}
          className={role === "deliverer" ? "primary-button" : "secondary-button"}
          onClick={() => switchRole("deliverer")}
        >
          我是交付者（接单）
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={role === "partner"}
          className={role === "partner" ? "primary-button" : "secondary-button"}
          onClick={() => switchRole("partner")}
        >
          我是区域合作商（市代/省代）
        </button>
      </div>

      {role === "founder" ? (
        <div className="extension-stack" role="tabpanel" aria-label="创业者体验区">
          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 1 / 4</p>
            <h2>拉一单赚多少？怎么锁住客户不丢单？</h2>
            <p>
              标准单拉单收益 <strong>¥11,550</strong>。创业者本质上是把企业痛点带回来的“传话筒”——不用懂技术、不用自己做交付。
            </p>
            <ul>
              <li>商机报备即触发归属保护期，防止沟通后被绕过飞单。</li>
              <li>平台配齐标准化诊断、方案与交付工程师，你只管维护老板关系。</li>
            </ul>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 2 / 4</p>
            <h2>30 秒生成破冰体检报告</h2>
            <p>
              见老板不知道怎么开场？直接拿现成的企业诊断示例报告做破冰由头，用具体问题代替空泛推销。
            </p>
            <p className="supporting-copy">
              破冰话术示例：“老板，我们刚用工具给同行业做了一份 AI 获客与官网体检，发现 3 个马上能补上的漏斗缺口，我发您看 2 分钟？”
            </p>
            <div className="form-actions">
              <a className="secondary-button" href="#diagnostics/sample">查看示范体检报告</a>
            </div>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 3 / 4</p>
            <h2>进厂傻瓜问卷（痛点采集表）</h2>
            <p>
              去到企业现场，照着大白话选择题勾选，填完表系统直接给出痛点清单与推荐切入场景，零技术压力。
            </p>
            <div className="form-actions">
              <a
                className="secondary-button"
                href="https://diag.fde18.com/#diagnostics"
                target="_blank"
                rel="noopener noreferrer"
              >
                打开傻瓜式痛点问卷
              </a>
            </div>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 4 / 4</p>
            <h2>10 分钟老板访谈卡 + 自填意向客户演练</h2>
            <p>照着下面 4 句大白话聊完，在下方随便填一个你想试的客户，立刻看成品摘要：</p>
            <ul>
              {INTERVIEW_QUESTIONS.map((q) => (
                <li key={q}>{q}</li>
              ))}
            </ul>
            <form onSubmit={handleDemoSubmit} className="extension-stack">
              <label className="field">
                <span>客户行业（示例演示）</span>
                <input
                  value={demoIndustry}
                  onChange={(event) => setDemoIndustry(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>老板最头疼的问题</span>
                <select value={demoPain} onChange={(event) => setDemoPain(event.target.value)}>
                  {Object.keys(PAIN_RECOMMENDATIONS).map((pain) => (
                    <option key={pain} value={pain}>{pain}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>补充口述要点（可选）</span>
                <input
                  value={demoNote}
                  onChange={(event) => setDemoNote(event.target.value)}
                  placeholder="例如：有 5 个外贸业务员，每天回复询盘太慢"
                />
              </label>
              <div className="form-actions">
                <button type="submit" className="primary-button">生成需求摘要与切入建议</button>
              </div>
            </form>
            {demoGenerated ? (
              <div className="notice" role="status">
                <p><strong>【示例演示】{demoIndustry} · 需求摘要</strong></p>
                <p>推荐切入场景：{recommendation.scene}</p>
                <p>给老板的话术：{recommendation.pitch}</p>
                <p>下一步动作：{recommendation.nextStep}</p>
                {demoNote.trim() ? <p>现场补充：{demoNote.trim()}</p> : null}
                <div className="form-actions">
                  <a className="primary-button" href="#register?entry=founder">保存并报备锁客（去注册）</a>
                </div>
              </div>
            ) : null}
          </article>
        </div>
      ) : null}

      {role === "deliverer" ? (
        <div className="extension-stack" role="tabpanel" aria-label="交付者体验区">
          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 1 / 4</p>
            <h2>热门高需交付单长什么样？</h2>
            <p>点击下方热门场景，查看标准单交付收益、工期与交付物清单：</p>
            <div className="form-actions">
              {DELIVERY_DEMO_ORDERS.map((order) => (
                <button
                  key={order.id}
                  type="button"
                  className={order.id === selectedOrder.id ? "primary-button" : "secondary-button"}
                  onClick={() => setSelectedOrderId(order.id)}
                >
                  {order.title}
                </button>
              ))}
            </div>
            <div className="notice">
              <p>
                <strong>{selectedOrder.title}</strong> · 标准交付收益 <strong>{selectedOrder.payout}</strong> · 预计工期 {selectedOrder.duration}
              </p>
              <p>{selectedOrder.summary}</p>
              <ul>
                {selectedOrder.deliverables.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 2 / 4</p>
            <h2>AI 帮你干掉 70% 文档重活</h2>
            <p>
              不用从零写方案、拆任务、编验收表——工作台根据客户问卷自动起草结构化交付方案与清单，你专注把技术落地跑通。
            </p>
            <div className="form-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setShowDocPreview((prev) => !prev)}
              >
                {showDocPreview ? "收起文档样例" : "预览 AI 生成方案与验收表样例"}
              </button>
            </div>
            {showDocPreview ? (
              <div className="notice" role="status">
                <p><strong>【示例演示】AI 起草交付包样例</strong></p>
                <ul>
                  <li>交付方案：自动对齐客户痛点、实施范围与不包含边界，避免需求蔓延。</li>
                  <li>任务拆解：按周拆成可勾选的标准子任务，每步明确输入与输出。</li>
                  <li>验收清单：自动生成可量化的交付核对项，客户签字即过关。</li>
                </ul>
              </div>
            ) : null}
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 3 / 4</p>
            <h2>节点验收留痕，告别扯皮稳拿尾款</h2>
            <p>
              每次交付只交关键节点的运行截图、配置与文件指纹；客户确认即留痕确权，按节点触发结算，不扯皮、不白干。
            </p>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 4 / 4</p>
            <h2>3 分钟入池接单指南</h2>
            <p>
              注册账号后提交你的过往交付案例或能力自证，审核通过即可进入平台真实派单池，就近承接匹配订单。
            </p>
            <div className="form-actions">
              <a className="primary-button" href="#register?entry=deliverer">注册并申请入池接单</a>
            </div>
          </article>
        </div>
      ) : null}

      {role === "partner" ? (
        <div className="extension-stack" role="tabpanel" aria-label="区域合作商体验区">
          <article className="card">
            <p className="eyebrow">示例演示 · 区域合作商（市代 / 省代）</p>
            <h2>区域合作模式与阶梯权益预览</h2>
            <p>
              适合在当地有企业资源或交付团队的合作伙伴：统一使用区域合作商入口登记意向级别（市代或省代）与目标区域，无需单独系统对接。
            </p>
            <ul>
              <li>市级代理：深耕本市中小企业客户资源，协同平台标准交付包快速复制。</li>
              <li>省级代理：统筹区域渠道与本地交付网络，享受对应阶梯运营支持。</li>
              <li>登录后可直接在「区域伙伴运营台」查看阶梯目录、提交资质自证与跟进运营待办。</li>
            </ul>
            <div className="form-actions">
              <a className="primary-button" href="#register?entry=partner">提交区域合作申请（去注册）</a>
            </div>
          </article>
        </div>
      ) : null}
    </section>
  )
}
