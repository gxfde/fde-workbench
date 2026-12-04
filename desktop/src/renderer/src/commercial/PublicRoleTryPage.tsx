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
  outOfScope: string
  acceptanceCriteria: string
}

const DELIVERY_DEMO_ORDERS: DeliveryDemoOrder[] = [
  {
    id: "ai-acquisition",
    title: "AI 获客线索清洗与破冰工作流（一期试点）",
    payout: "¥19,250",
    duration: "约 2 周",
    summary:
      "基于客户自有或合规公开线索，搭建自动清洗、意向分级与 AI 破冰初稿工作流（人工审核后发送），减少销售前期筛客耗时。",
    deliverables: [
      "目标客户画像、合规数据源清单与意向分级规则",
      "线索入库 → AI 破冰初稿 → 人工复核发送的标准化工作流（含回写表格/CRM）",
      "上线试运行记录、操作手册与 30 条真实线索盲测验收表",
    ],
    outOfScope: "不含反爬绕过/非合规数据抓取、不含全自动群发与第三方账号封禁兜底、不承诺成单转化率。",
    acceptanceCriteria: "30 条客户自有样本线索跑通清洗与分级，人工复核发信链路零阻塞、输出格式 100% 达标即过关。",
  },
  {
    id: "ai-service",
    title: "AI 智能客服与工单分流（一期试点）",
    payout: "¥19,250",
    duration: "约 2 周",
    summary:
      "限定单一接入渠道（如官网 H5 或企微客服），接入企业高频静态问答与售后规则，自动应答并把复杂/敏感问题准确转人工。",
    deliverables: [
      "高频问答知识清单（首批 50–100 条）与明确拒答红线表",
      "单渠道客服机器人配置、意图分流与人工兜底工单链路",
      "50 条基准测试题盲测报告与试运行对话质检验收表",
    ],
    outOfScope: "不含多平台同时对接、不含查订单/退款/改地址等 ERP 写操作接口开发、不含 7×24 人工坐席托管。",
    acceptanceCriteria: "50 条基准题集盲测：标准问答命中率 ≥ 85%、敏感/越界问题 100% 触发拒答或转人工即验收。",
  },
  {
    id: "kb-build",
    title: "企业内部知识库搭建（一期试点）",
    payout: "¥19,250",
    duration: "约 2–3 周",
    summary:
      "将客户已整理好的首批核心业务文档（制度、产品参数、标准报价口径）结构化入库，支持员工按角色检索并附带原文溯源。",
    deliverables: [
      "知识分类目录、基础角色权限（最多 3 档）与文档更新维护规范",
      "首批不超过 30 份客户结构化文档清洗入库与检索调优",
      "30 个典型业务问答溯源测试记录与员工上手培训手册",
    ],
    outOfScope: "不含散落微信群聊天记录人工翻找整理、不含非标手写单据 OCR 批量修复、不含现有 ERP/OA 深度改造。",
    acceptanceCriteria: "首批文档全部入库且权限隔离验证通过，30 个业务检索测试均返回准确原文出处（零编造报价）即验收。",
  },
  {
    id: "geo-opt",
    title: "官网 GEO / AI 搜索可见度优化（一期试点）",
    payout: "¥19,250",
    duration: "约 1–2 周",
    summary:
      "针对企业官网技术结构、Schema 标记与核心产品页进行结构化改造，提升主流 AI 搜索引擎对企业核心信息的准确抓取与引用能力。",
    deliverables: [
      "官网 AI 抓取可读性诊断报告与技术/内容改造清单",
      "首页 + 最多 5 个核心产品/服务页结构化内容重写与 Schema 落地",
      "20 个核心业务词上线前后主流 AI 问答抓取复测对照记录",
    ],
    outOfScope: "不含整站视觉重设计或 CMS 重构、不含第三方自媒体矩阵代运营、不承诺特定关键词永久排名第一。",
    acceptanceCriteria: "改造清单技术项与核心页 100% 上线通过结构校验，并交付 20 个基准词复测对照留痕报告即验收。",
  },
]

const INTERVIEW_QUESTIONS = [
  "1. 老板，咱们现在最耗人手、最容易出错的一块活是什么？（获客 / 客服 / 查资料 / 报价）",
  "2. 这块活现在几个人在做？如果能省下一半时间，最想先解决哪一步？",
  "3. 咱们现有的资料（产品表、聊天记录、制度文档）大概放在哪里？方便整理吗？",
  "4. 如果两周内先做出一个能直接用起来的小成品，您最看重哪个结果？",
]

const PAIN_RECOMMENDATIONS: Record<
  string,
  {
    scene: string
    duration: string
    pitch: string
    pitfallChecks: string[]
    nextStep: string
  }
> = {
  获客难: {
    scene: "AI 获客线索清洗与破冰工作流（一期试点）",
    duration: "约 2 周",
    pitch: "先拿 30 条您手头现有或公开名录线索跑一遍自动清洗和分级，把业务员每天筛客的时间省下来，满意再谈二期。",
    pitfallChecks: [
      "确认客户是否已有现成线索表或合规公开渠道（明确不做违规爬虫与全自动群发）",
      "确认是谁拍板采购、由哪位销售主管配合验收前 30 条样本",
    ],
    nextStep: "用客户代号在系统报备锁客，平台匹配交付工程师出《一期试点范围与验收表》。",
  },
  客服忙: {
    scene: "AI 智能客服与工单分流（一期试点）",
    duration: "约 2 周",
    pitch: "先把官网或企微里最重复的 50–100 个咨询交给 AI 应答，复杂售后和议价 100% 转回人工，先减负再扩渠道。",
    pitfallChecks: [
      "确认一期只接哪一个核心渠道（官网 H5 或企微），避免一上来就要打通全部系统",
      "确认客户能否提供 20–50 条真实高频问答，并划清哪些敏感问题必须转人工",
    ],
    nextStep: "收集首批高频问答清单并报备锁客，交付工程师 2 周内完成配置与 50 题盲测验收。",
  },
  资料乱: {
    scene: "企业内部知识库搭建（一期试点）",
    duration: "约 2–3 周",
    pitch: "先挑最常用的 30 份制度、产品参数和报价单结构化入库，员工提问直接带原文出处，不编造报价、新人上手快。",
    pitfallChecks: [
      "确认客户能提供已整理好的电子版文档（一期不含翻找微信群聊天记录）",
      "确认权限分层需求（如老板 / 销售 / 售后最多 3 档），明确敏感报价的可见范围",
    ],
    nextStep: "盘点 3 类最常用文档目录并报备锁客，进入标准试点交付与 30 题溯源验收。",
  },
  官网没流量: {
    scene: "官网 GEO / AI 搜索可见度优化（一期试点）",
    duration: "约 1–2 周",
    pitch: "现在采购商直接问 AI 找供应商，我们先帮您把官网首页和 5 个核心产品页改造成 AI 读得懂、愿意引用的结构。",
    pitfallChecks: [
      "确认客户拥有官网后台修改权限或技术对接人，确保改造清单能顺利上线",
      "和老板对齐 20 个最想被搜到的核心业务词，作为上线前后复测对照基准",
    ],
    nextStep: "先发一份示例体检报告破冰，约老板 10 分钟确认主推产品线后报备锁客。",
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
    try {
      window.sessionStorage.setItem(
        "fde_try_draft_v1",
        JSON.stringify({
          industry: demoIndustry.trim(),
          pain: demoPain,
          note: demoNote.trim(),
        }),
      )
    } catch {
      // 隐私模式下忽略 storage 写入失败
    }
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
          <a className="secondary-button" href="https://fde18.com/" target="_blank" rel="noopener noreferrer">返回官网</a>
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
              以标准一期试点单（合同额 ¥55,000）为例，拉单收益 <strong>¥11,550</strong>（示例口径，实际以签约回款为准，不构成收益承诺）。创业者核心做“客户关系与痛点引荐”——不用懂技术、不用自己写代码做交付。
            </p>
            <ul>
              <li><strong>防飞单锁客（30 天保护期）：</strong>商机报备后经<strong>企业确认 → 平台确权 → 设定保护期</strong>三步，自保护期设定起算 <strong>30 天归属保护期</strong>（到期前可申请续期），保护期内成交均计入你的报备归属，防止沟通后被绕过私下成交。</li>
              <li><strong>透明结算：</strong>按客户真实回款节点触发结算，不画饼、不垫资；零加盟费、零押金。</li>
              <li><strong>平台兜底交付：</strong>平台配齐标准化诊断、方案与经认证的交付工程师，你专注维护老板信任。</li>
            </ul>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 2 / 4</p>
            <h2>30 秒破冰体检报告：让老板愿意花 2 分钟看</h2>
            <p>
              见老板不知道怎么开场？不要空泛推销“AI 转型”，直接发一份同行业脱敏体检示例报告做破冰由头，用具体问题打开话匣子。
            </p>
            <ul>
              <li>报告含 3 项硬货：现状痛点扫描、3 个两周内可落地的试点切入点、明确的一期投入与不做边界。</li>
            </ul>
            <p className="supporting-copy">
              可直接照发的微信开场白：“王总，刚整理了一份咱们同行业的 AI 落地体检示例，列出 3 个不用大动现有系统、两周就能试跑的减负切入点，发您看 2 分钟参考？”
            </p>
            <div className="form-actions">
              <a className="secondary-button" href="#diagnostics/sample">查看示范体检报告</a>
            </div>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 3 / 4</p>
            <h2>进厂傻瓜问卷（痛点采集表）</h2>
            <p>
              去到企业现场，照着 5 道大白话选择题勾选，2 分钟即可生成痛点初诊清单与推荐一期试点场景，零技术压力。
            </p>
            <ul>
              <li><strong>保护你的人脉隐私：</strong>现场填表支持使用客户代号，无需提前暴露客户真实公司名与老板手机号。</li>
              <li><strong>即填即出建议：</strong>自动区分“值得先做试点”和“暂不建议投入”的环节，帮你在老板面前建立专业信任。</li>
            </ul>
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
            <p>照着下面 4 句大白话聊完，在下方随便填一个你想试的客户（支持用代号），立刻看成品切入建议与防踩坑清单：</p>
            <ul>
              {INTERVIEW_QUESTIONS.map((q) => (
                <li key={q}>{q}</li>
              ))}
            </ul>
            <form onSubmit={handleDemoSubmit} className="extension-stack">
              <label className="field">
                <span>客户行业或代号（示例演示）</span>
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
                <p><strong>【示例演示】{demoIndustry} · 需求摘要与试点切入卡</strong></p>
                <p>
                  <strong>推荐一期试点包：</strong>{recommendation.scene}（参考工期 {recommendation.duration} · 标准单拉单收益示例 <strong>¥11,550</strong>）
                </p>
                <p><strong>给老板的破冰话术：</strong>“针对{demoIndustry}的{demoPain}问题，{recommendation.pitch}”</p>
                <p><strong>进场前必问（防踩坑确认）：</strong></p>
                <ul>
                  {recommendation.pitfallChecks.map((check) => (
                    <li key={check}>{check}</li>
                  ))}
                </ul>
                <p><strong>下一步动作：</strong>{recommendation.nextStep}</p>
                {demoNote.trim() ? <p><strong>现场补充记录：</strong>{demoNote.trim()}</p> : null}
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
            <h2>热门标准化一期试点包长什么样？</h2>
            <p>
              以下均以标准一期试点单（合同额 ¥55,000）为例，超出试点范围或需深度对接 ERP/多系统的需求另行报价；点击查看交付物、明确不做边界与验收口径：
            </p>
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
              <p><strong>标准交付物：</strong></p>
              <ul>
                {selectedOrder.deliverables.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              <p><strong>明确不做（防需求蔓延）：</strong>{selectedOrder.outOfScope}</p>
              <p><strong>验收过关口径：</strong>{selectedOrder.acceptanceCriteria}</p>
            </div>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 2 / 4</p>
            <h2>AI 帮你干掉 70% 文档重活</h2>
            <p>
              不用从零写方案、拆任务、编验收表——工作台根据客户问卷自动起草结构化交付方案与清单，经你人工复核后直接进入门禁留痕，你专注把技术落地跑通。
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
                <p><strong>【示例演示】AI 起草交付包微型样例 · AI 智能客服一期试点</strong></p>
                <ul>
                  <li>
                    <strong>范围边界（不包含）：</strong>仅接入官网 H5 单渠道与 80 条静态高频问答；不含查订单/退款写操作接口，不含客户历史聊天记录清洗。
                  </li>
                  <li>
                    <strong>验收核对项 #1（标准问答）：</strong>50 条客户签字确认的基准测试题集盲测，命中率 ≥ 85%，附只追加测试执行日志。
                  </li>
                  <li>
                    <strong>验收核对项 #2（拒答红线）：</strong>10 条越界/敏感问法（如口头承诺打折、索要未公开报价）100% 触发拒答并转人工工单。
                  </li>
                  <li>
                    <strong>门禁留痕（G6/G8）：</strong>配置截图、测试日志与操作手册登记文件指纹，客户确认即锁档触发节点结算。
                  </li>
                </ul>
              </div>
            ) : null}
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 3 / 4</p>
            <h2>节点验收留痕，告别扯皮稳拿尾款</h2>
            <p>
              工作台用 G1–G9 门禁机制保护交付工程师：每个关键节点都有明确的输入输出与客户确认留痕，不靠口头约定、不白干。
            </p>
            <ul>
              <li><strong>需求冻结防加活（G3）：</strong>一期范围与“明确不做”清单双方确认锁档，中途新增需求走变更另计。</li>
              <li><strong>测试留痕防反悔（G6）：</strong>基准题集盲测记录只追加不可篡改，达标即满足技术验收条件。</li>
              <li><strong>封包指纹锁尾款（G8/G9）：</strong>交付物只登记来源指针与 sha256 文件指纹，客户确认上线即触发节点结算。</li>
            </ul>
          </article>

          <article className="card">
            <p className="eyebrow">示例演示 · 卡片 4 / 4</p>
            <h2>3 分钟入池接单指南</h2>
            <p>
              面向具备 AI 工作流、RAG 知识库、智能客服或企业系统集成经验的独立交付工程师与技术团队：
            </p>
            <ul>
              <li><strong>零入池费、零保证金：</strong>不收会员费，不搞低价竞标比稿。</li>
              <li><strong>注册即可登录，资质审核后置：</strong>注册并验证邮箱即可直接登录工作台浏览；接单前须提交 1 份过往交付案例或能力自证，人工审核通过后进入平台<strong>交付任务池（试点单池）</strong>，未通过会告知具体缺项并支持补交。</li>
              <li><strong>先看范围再自主接单：</strong>当前试点单由平台按技能标签与所在城市从任务池<strong>人工指派</strong>，你先看清楚范围边界与验收口径再决定是否接单；<strong>六城自动派单撮合引擎默认关闭、不承诺开闸时间</strong>，任务池指派与撮合开闸均以平台当期公告为准。</li>
            </ul>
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
              <li><strong>每行政区一位独家 · 不跨区：</strong>按行政区划授权独家合作席位，避免区域内恶性竞争。</li>
              <li><strong>不收加盟费、不收保证金：</strong>具体合作条件与阶梯权益按区域能级以经复核的书面材料为准，不承诺稳赚包回本。</li>
              <li><strong>注册即可登录，授牌前人工审核：</strong>完成注册并验证邮箱即可登录查看「区域伙伴运营台」；正式授牌与区域授权须在提交资质自证后由总部人工复核，未开放区域不预先授意宣传。</li>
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
