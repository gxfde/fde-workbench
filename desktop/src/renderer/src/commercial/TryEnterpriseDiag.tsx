import { useMemo, useState } from "react"

/**
 * 企业主（老板）仿真沙盘（goal-trydemo R3）。
 *
 * 纪律（任务书 goal-trydemo-体验页仿真沙盘-任务书-v1.md）：
 *
 * 1. **纯前端确定性交互、零网络请求、零 LLM 消耗**——本文件不得出现
 *    fetch / XMLHttpRequest / EventSource / WebSocket；不引任何 `/api/`。
 * 2. **展示口径与工具内示例报告一致**——角标在场、声明「非实时诊断结果」、
 *    **无分数、无评级百分比、无补贴金额**（未溯源的数字一律不写）；
 *    金额只出现既有标准单口径（合同额示例 ¥55,000）。
 * 3. **不承诺结果**——不出现「保证降本 / 必定提效 / 涨单」类话术；
 *    一律写成「若两周内先试跑一个试点」。
 * 4. 本文件是**独立静态内容**，不复用 `#diagnostics/sample` 的报告本体，
 *    也不改动该页面。
 */

/** 标准一期试点单合同额示例（既有标准单口径）。 */
const STANDARD_CONTRACT = "¥55,000"

type IndustryKey = "manufacturing" | "trade" | "service" | "retail"

type Diagnosis = {
  /** 行业标签。 */
  industry: string
  /** 三条现状痛点（定性表述，无数字）。 */
  findings: { stage: string; problem: string }[]
  /** 两周内可试跑的切入点。 */
  firstStep: { when: string; what: string; output: string }
  /** 试点包名与工期。 */
  packageName: string
  duration: string
  /** 一期明确不做的边界。 */
  notInScope: string
  /** 验收口径。 */
  acceptance: string
}

const DIAGNOSES: Record<IndustryKey, Diagnosis> = {
  manufacturing: {
    industry: "零部件 / 机械制造",
    findings: [
      { stage: "识别", problem: "老板最耗人手的活分散在报价、跟单、查参数三处，谁接手都靠口头交接。" },
      { stage: "定位", problem: "产品参数散落在各自电脑里的表格，新人查一个规格要问一圈。" },
      { stage: "处置", problem: "报价口径靠老师傅记忆，换个人报出去的价格常常对不上。" },
    ],
    firstStep: {
      when: "第一周",
      what: "把最常用的产品参数、报价口径与售后规则整理进知识库，按角色检索并附原文出处",
      output: "一份知识分类目录 + 首批结构化文档入库 + 员工检索测试记录",
    },
    packageName: "企业内部知识库搭建（一期试点）",
    duration: "约 2–3 周",
    notInScope:
      "一期不含散落聊天记录人工翻找整理、不含非标手写单据 OCR 批量修复、不含现有 ERP/OA 深度改造；不含承诺报价单自动生成的准确率。",
    acceptance:
      "首批文档全部入库且权限隔离验证通过，业务检索测试均返回准确原文出处（零编造报价）即验收。",
  },
  trade: {
    industry: "外贸 / 出口型工厂",
    findings: [
      { stage: "识别", problem: "业务员每天花大半时间筛线索、写信，真正谈单的时间被挤掉。" },
      { stage: "定位", problem: "询盘线索散在邮箱和表格里，没有分级，同一条线索被多人重复跟。" },
      { stage: "处置", problem: "破冰第一封邮件全靠手写，风格与信息完整度因人而异。" },
    ],
    firstStep: {
      when: "第一周",
      what: "把手头现有或合规公开线索跑一遍自动清洗与意向分级，AI 出破冰初稿、人工复核后发送",
      output: "一份线索分级规则 + 可跑通的清洗与初稿工作流 + 盲测验收表",
    },
    packageName: "AI 获客线索清洗与破冰工作流（一期试点）",
    duration: "约 2 周",
    notInScope:
      "不含反爬绕过与非合规数据抓取、不含全自动群发与第三方账号封禁兜底、不承诺成单转化率与询盘数量。",
    acceptance:
      "客户自有样本线索跑通清洗与分级，人工复核发信链路零阻塞、输出格式达标即过关。",
  },
  service: {
    industry: "本地服务 / 连锁门店",
    findings: [
      { stage: "识别", problem: "客服被同样的高频问题反复占住，复杂咨询要等人工很久。" },
      { stage: "定位", problem: "没有成文的问答与拒答规则，新人上手全靠听录音。" },
      { stage: "处置", problem: "议价、承诺类问题没有红线，答错就是实际损失。" },
    ],
    firstStep: {
      when: "第一周",
      what: "只接一个核心渠道（官网或企微），把高频静态问答交给 AI 应答，复杂与敏感问题转人工",
      output: "一份问答知识清单与拒答红线表 + 单渠道配置 + 基准题盲测报告",
    },
    packageName: "AI 智能客服与工单分流（一期试点）",
    duration: "约 2 周",
    notInScope:
      "不含多平台同时对接、不含查订单/退款/改地址等 ERP 写操作接口开发、不含 7×24 人工坐席托管；不含承诺接待量与转化提升幅度。",
    acceptance:
      "基准题集盲测：标准问答命中率达标、敏感与越界问题 100% 触发拒答或转人工即验收。",
  },
  retail: {
    industry: "品牌 / 零售门店",
    findings: [
      { stage: "识别", problem: "客户现在直接问 AI 找供应商，官网能不能被 AI 读懂没人确认过。" },
      { stage: "定位", problem: "核心产品页的结构与标记混乱，AI 抓不准、抓到也引用不对。" },
      { stage: "处置", problem: "不知道哪些业务词该被搜到，改造后也没有对照记录可查。" },
    ],
    firstStep: {
      when: "第一周",
      what: "先做官网 AI 抓取可读性诊断，把首页与核心产品页结构化改造并落地标记",
      output: "一份抓取可读性诊断报告 + 改造清单 + 核心业务词上线前后复测对照记录",
    },
    packageName: "官网 GEO / AI 搜索可见度优化（一期试点）",
    duration: "约 1–2 周",
    notInScope:
      "不含整站视觉重设计或 CMS 重构、不含第三方自媒体矩阵代运营、不承诺特定关键词永久排名第一。",
    acceptance:
      "改造清单技术项与核心页全部上线通过结构校验，并交付基准词复测对照留痕报告即验收。",
  },
}

const INDUSTRY_OPTIONS: { key: IndustryKey; label: string }[] = [
  { key: "manufacturing", label: "零部件 / 机械制造" },
  { key: "trade", label: "外贸 / 出口型工厂" },
  { key: "service", label: "本地服务 / 连锁门店" },
  { key: "retail", label: "品牌 / 零售门店" },
]

export function TryEnterpriseDiag() {
  const [industryKey, setIndustryKey] = useState<IndustryKey>("trade")
  const [showReport, setShowReport] = useState(false)

  const diagnosis = useMemo(() => DIAGNOSES[industryKey], [industryKey])

  return (
    <div className="try-sandbox" role="tabpanel" aria-label="企业主仿真沙盘">
      <div className="diag-sample-notice" role="note">
        <p className="diag-sample-notice-title">示例内容 · 非实时诊断结果</p>
        <ul>
          <li>下列体检结论均为<strong>示例</strong>：按公开案例与脱敏交付件整理改写，不是对任何企业的实时诊断。</li>
          <li>示例内不含评分、评级百分比与补贴金额——未溯源的数字一律不写。</li>
          <li>本页为纯前端仿真演示：零网络请求、零 LLM 消耗，不收集任何访客信息。</li>
        </ul>
      </div>

      <article className="card try-sandbox-card">
        <p className="eyebrow">示例演示 · 30 秒破冰体检</p>
        <h2>先选个行业，看我们怎么给你开第一刀</h2>
        <p className="supporting-copy">
          选一个最接近你的行业，看一份体检示例长什么样——三段硬货：现状痛点、两周内能试跑的
          切入点、以及<strong>明确不做的边界</strong>。
        </p>
        <div className="form-actions">
          {INDUSTRY_OPTIONS.map((option) => (
            <button
              key={option.key}
              type="button"
              className={option.key === industryKey ? "primary-button" : "secondary-button"}
              onClick={() => setIndustryKey(option.key)}
            >
              {option.label}
            </button>
          ))}
        </div>
        <div className="form-actions">
          <button type="button" className="primary-button" onClick={() => setShowReport(true)}>
            生成体检报告（示例演示）
          </button>
        </div>
      </article>

      {showReport ? (
        <article className="card try-sandbox-card">
          <p className="eyebrow">示例案例 · 据公开案例整理</p>
          <h2>{diagnosis.industry} · AI 落地体检（示例）</h2>

          <section className="try-report-section">
            <h3>现状与问题</h3>
            <ul>
              {diagnosis.findings.map((finding) => (
                <li key={finding.stage}>
                  <strong>{finding.stage}</strong>
                  <span>{finding.problem}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="try-report-section">
            <h3>第一步</h3>
            <p>
              <strong>{diagnosis.firstStep.when}</strong>：{diagnosis.firstStep.what}
              ——产出：{diagnosis.firstStep.output}
            </p>
          </section>

          <section className="try-report-section">
            <h3>一期试点包与边界</h3>
            <p>
              <strong>推荐试点包：</strong>{diagnosis.packageName}（参考工期 {diagnosis.duration} ·
              标准一期试点单合同额示例 {STANDARD_CONTRACT}）
            </p>
            <p><strong>明确不做：</strong>{diagnosis.notInScope}</p>
            <p><strong>验收口径：</strong>{diagnosis.acceptance}</p>
          </section>

          <section className="try-report-section">
            <h3>怎么往下走</h3>
            <ul>
              <li>先谈一个标准一期试点包的范围与验收线，双方书面确认后开工。</li>
              <li>试点期内只跑一个闭环：能跑通、能验收、能量出效果，再谈二期。</li>
              <li>试点由平台配齐诊断、方案与经认证的交付工程师，企业方只需一位能拍板的负责人配合验收。</li>
            </ul>
          </section>

          <div className="form-actions">
            <a className="primary-button" href="#register?entry=enterprise">
              注册企业账号，开始第一步（去注册）
            </a>
            <a className="secondary-button" href="#diagnostics/sample">
              看完整示例报告
            </a>
          </div>
        </article>
      ) : null}
    </div>
  )
}
