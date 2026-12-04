import { useMemo, useState } from "react"

/**
 * 交付者（接单）仿真沙盘（goal-trydemo R2）。
 *
 * 纪律（任务书 goal-trydemo-体验页仿真沙盘-任务书-v1.md）：
 *
 * 1. **纯前端确定性交互、零网络请求、零 LLM 消耗**——本文件不得出现
 *    fetch / XMLHttpRequest / EventSource / WebSocket；不引任何 `/api/`。
 * 2. **门禁清单只引 G1–G9 名称**，不扩写门禁判定逻辑、不承诺门禁通过；
 *    所有通过状态一律带「示例演示 / 仿真」字样，不得呈现为真实业务留痕。
 * 3. **金额只引 ADR-011 既有口径**——交付方 35%（池内 50 份），标准单示例
 *    交付收益 ¥19,250。不自编比例、不新增报价数字。
 * 4. **标准单包内容沿用既有 DELIVERY_DEMO_ORDERS**，本文件只做展示切换，
 *    不新编案例。
 */

/** 标准交付收益示例（ADR-011 交付 35% × 标准单 T ＝ ¥55,000）。 */
const DELIVERY_PAYOUT = "¥19,250"

/** G1–G9 门禁名称——与 server/seeds/gates.json 的 gate_name 一致（只列名称，不复述判定逻辑）。 */
const GATE_SEQUENCE: { key: string; name: string }[] = [
  { key: "G1", name: "线索资格门" },
  { key: "G2", name: "真需求门" },
  { key: "G3", name: "诊断开工门" },
  { key: "G4", name: "试点签约门" },
  { key: "G5", name: "建档门" },
  { key: "G6", name: "发现门" },
  { key: "G7", name: "设计门" },
  { key: "G8", name: "试点毕业门" },
  { key: "G9", name: "上线门" },
]

type DemoOrder = {
  id: string
  title: string
  payout: string
  duration: string
  summary: string
  deliverables: string[]
  outOfScope: string
  acceptanceCriteria: string
}

/**
 * 标准单包（沿用既有体验页文案，不新编）。
 */
const DEMO_ORDERS: DemoOrder[] = [
  {
    id: "ai-acquisition",
    title: "AI 获客线索清洗与破冰工作流（一期试点）",
    payout: DELIVERY_PAYOUT,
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
    payout: DELIVERY_PAYOUT,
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
    payout: DELIVERY_PAYOUT,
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
    payout: DELIVERY_PAYOUT,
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

/** 仿真项目任务清单（示例演示；勾选即推进本地状态）。 */
const DEMO_TASKS: { id: string; title: string; gate: string; owner: string }[] = [
  { id: "t1", title: "确认一期范围与「明确不做」清单，书面锁档", gate: "G3", owner: "交付者 + 客户签字" },
  { id: "t2", title: "建立项目档案，登记首批文档目录与权限分档", gate: "G5", owner: "交付者" },
  { id: "t3", title: "接入单渠道并配置高频问答与拒答红线", gate: "G6", owner: "交付者" },
  { id: "t4", title: "50 条基准题盲测，登记只追加测试执行日志", gate: "G6", owner: "交付者 + 客户确认" },
  { id: "t5", title: "核心页结构化改造与 Schema 落地，结构校验通过", gate: "G7", owner: "交付者" },
  { id: "t6", title: "交付物登记来源指针与 sha256 指纹，客户确认上线", gate: "G8", owner: "交付者 + 客户确认" },
]

export function TryDelivererConsole() {
  const [orderId, setOrderId] = useState<string>(DEMO_ORDERS[0].id)
  const [doneTasks, setDoneTasks] = useState<string[]>([])
  const [toast, setToast] = useState("")

  const selectedOrder = useMemo(
    () => DEMO_ORDERS.find((item) => item.id === orderId) ?? DEMO_ORDERS[0],
    [orderId],
  )

  /** 进度：已完成任务数 / 总数（本地计算）。 */
  const progress = Math.round((doneTasks.length / DEMO_TASKS.length) * 100)

  /** 门禁推进：已完成任务涉及的门禁按顺序点亮（示例演示，非真实判定）。 */
  const reachedGates = useMemo(() => {
    const gates = new Set<string>()
    for (const task of DEMO_TASKS) {
      if (doneTasks.includes(task.id)) gates.add(task.gate)
    }
    return gates
  }, [doneTasks])

  function toggleTask(taskId: string, gate: string): void {
    const next = doneTasks.includes(taskId)
      ? doneTasks.filter((item) => item !== taskId)
      : [...doneTasks, taskId]
    setDoneTasks(next)
    if (next.includes(taskId) && gate === "G6") {
      setToast("【示例演示】验收留痕已登记（示例）——测试日志只追加、不可篡改。")
    }
  }

  return (
    <div className="try-sandbox" role="tabpanel" aria-label="交付者仿真沙盘">
      {toast ? (
        <div className="notice" role="status">
          <p>{toast}</p>
          <div className="form-actions">
            <button type="button" className="secondary-button" onClick={() => setToast("")}>
              知道了
            </button>
          </div>
        </div>
      ) : null}

      {/* 接单池 */}
      <article className="card try-sandbox-card">
        <p className="eyebrow">示例演示 · 接单池（标准一期试点包）</p>
        <h2>先看范围边界，再决定接不接</h2>
        <p className="supporting-copy">
          以下均为标准一期试点单（合同额 ¥55,000），标准交付收益示例 <strong>{DELIVERY_PAYOUT}</strong>；
          超出试点范围或需深度对接 ERP/多系统的需求另行报价。
        </p>
        <div className="form-actions">
          {DEMO_ORDERS.map((order) => (
            <button
              key={order.id}
              type="button"
              className={order.id === selectedOrder.id ? "primary-button" : "secondary-button"}
              onClick={() => setOrderId(order.id)}
            >
              {order.title}
            </button>
          ))}
        </div>
        <div className="notice">
          <p>
            <strong>{selectedOrder.title}</strong> · 标准交付收益 <strong>{selectedOrder.payout}</strong> ·
            预计工期 {selectedOrder.duration}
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

      {/* 仿真项目面板 */}
      <article className="card try-sandbox-card">
        <p className="eyebrow">示例演示 · 仿真项目面板</p>
        <h2>一个项目长什么样（仿真演示）</h2>
        <p className="supporting-copy">
          勾选任务推进本地演示状态；门禁按任务涉及的门依次点亮。<strong>全部为仿真演示</strong>，
          不产生任何真实留痕、不代表任何门禁已真实通过。
        </p>

        <div className="completion-row">
          <strong>任务进度（示例）</strong>
          <span className="muted">
            {doneTasks.length} / {DEMO_TASKS.length} · {progress}%
          </span>
        </div>
        <div className="try-progress" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} aria-label="仿真任务进度">
          <div className="try-progress-fill" style={{ width: `${progress}%` }} />
        </div>

        <div className="try-console-grid">
          <section className="try-console-tasks" aria-label="仿真任务列表">
            <h3>任务清单（示例）</h3>
            <ul>
              {DEMO_TASKS.map((task) => {
                const done = doneTasks.includes(task.id)
                return (
                  <li key={task.id} className={done ? "try-task-done" : "try-task-todo"}>
                    <label>
                      <input
                        type="checkbox"
                        checked={done}
                        onChange={() => toggleTask(task.id, task.gate)}
                      />
                      <span>
                        <strong>{task.title}</strong>
                        <span className="try-task-meta">
                          {task.gate} · {task.owner}
                        </span>
                      </span>
                    </label>
                  </li>
                )
              })}
            </ul>
          </section>

          <section className="try-console-gates" aria-label="门禁进度">
            <h3>G1–G9 门禁进度（示例）</h3>
            <ol>
              {GATE_SEQUENCE.map((gate) => {
                const reached = reachedGates.has(gate.key)
                return (
                  <li key={gate.key} className={reached ? "try-gate-done" : "try-gate-todo"}>
                    <span className="badge">{reached ? "已推进" : "未开始"}</span>
                    <strong>{gate.key}</strong>
                    <span>{gate.name}</span>
                  </li>
                )
              })}
            </ol>
            <p className="supporting-copy">
              门禁判定以真实项目工作台为准；本页只演示节点顺序，不复述也不替代任何门禁规则。
            </p>
          </section>

          <section className="try-console-deliverables" aria-label="交付物清单">
            <h3>交付物清单（示例）</h3>
            <ul>
              {selectedOrder.deliverables.map((item, index) => (
                <li key={item}>
                  <span className="badge muted">{`D-${index + 1}`}</span> {item}
                </li>
              ))}
            </ul>
            <p className="supporting-copy">
              真实交付物只登记来源指针与 sha256 指纹，原件不进系统、不进仓库。
            </p>
          </section>
        </div>

        <div className="form-actions">
          <a className="primary-button" href="#register?entry=deliverer">
            注册并申请入池接单（去注册）
          </a>
          <a className="secondary-button" href="#try/partner">看区域合作商玩法</a>
        </div>
      </article>

      {/* 入池指南 */}
      <article className="card try-sandbox-card">
        <p className="eyebrow">示例演示 · 3 分钟入池接单指南</p>
        <h2>接单前先把这三件事想清楚</h2>
        <p className="supporting-copy">
          面向具备 AI 工作流、RAG 知识库、智能客服或企业系统集成经验的独立交付工程师与技术团队：
        </p>
        <ul>
          <li>
            <strong>零入池费、零保证金：</strong>不收会员费，不搞低价竞标比稿。
          </li>
          <li>
            <strong>注册即可登录，资质审核后置：</strong>注册并验证邮箱即可直接登录工作台浏览；
            接单前须提交 1 份过往交付案例或能力自证，人工审核通过后进入平台
            <strong>交付任务池（试点单池）</strong>，未通过会告知具体缺项并支持补交。
          </li>
          <li>
            <strong>先看范围再自主接单：</strong>当前试点单由平台按技能标签与所在城市从任务池
            <strong>人工指派</strong>，你先看清楚范围边界与验收口径再决定是否接单；
            <strong>六城自动派单撮合引擎默认关闭、不承诺开闸时间</strong>，任务池指派与撮合开闸均以平台当期公告为准。
          </li>
        </ul>
      </article>
    </div>
  )
}
