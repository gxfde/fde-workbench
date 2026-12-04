import { useEffect, useState } from "react"

import "./try-sandbox.css"

import { TryDelivererConsole } from "./TryDelivererConsole"
import { TryEnterpriseDiag } from "./TryEnterpriseDiag"
import { TryFounderWizard } from "./TryFounderWizard"

/**
 * 免登录公开面：角色体验中心（路线 B 批次 1 ＋ goal-trydemo 仿真沙盘改造）。
 *
 * 严格守则：
 * 1. 纯前端确定性交互，零网络请求、零 LLM 消耗、零 URL 抓取（守 D-2 与防 SSRF）。
 * 2. 对外只报 ADR-011 标准单金额（拉单 ¥11,550、交付 ¥19,250），不报百分比。
 * 3. 显式带「示例演示」角标；转化动作跳转四入口统一注册页并预选对应角色 Tab。
 *
 * goal-trydemo 改造口径（2026-12-04）：
 * - 三角色改为**可交互仿真沙盘**（创业者分步向导 / 交付者仿真项目面板 /
 *   企业主体检沙盘），访客像预先玩了一遍真系统；区域合作商 Tab 保留既有说明。
 * - 三个沙盘均为纯前端本地状态，**零网络请求**。
 */

export type TryRole = "enterprise" | "founder" | "deliverer" | "partner"

interface PublicRoleTryPageProps {
  initialRole?: TryRole
}

/** 体验角色 → 注册入口映射（注册页四入口一致）。 */
const ROLE_REGISTER_ENTRY: Record<TryRole, "enterprise" | "founder" | "deliverer" | "partner"> = {
  enterprise: "enterprise",
  founder: "founder",
  deliverer: "deliverer",
  partner: "partner",
}

/** 角色 Tab 清单（顺序＝注册四入口顺序，企业主在前）。 */
const ROLE_TABS: { key: TryRole; label: string }[] = [
  { key: "enterprise", label: "我是企业主（找服务商）" },
  { key: "founder", label: "我是创业者（拉单）" },
  { key: "deliverer", label: "我是交付者（接单）" },
  { key: "partner", label: "我是区域合作商（市代/省代）" },
]

export function PublicRoleTryPage({ initialRole = "founder" }: PublicRoleTryPageProps) {
  const [role, setRole] = useState<TryRole>(initialRole)

  // 路由角色变化时同步（同一 SPA 会话内 hash 直达 / 后退前进均需跟随；
  // 与 EnterpriseRegisterPage 的 initialEntry 同步同款）。
  useEffect(() => {
    setRole(initialRole)
  }, [initialRole])

  function switchRole(next: TryRole): void {
    setRole(next)
    window.location.hash = `#try/${next}`
  }

  /** 沙盘终点写回草稿（键位与既有体验页、注册页一致）。 */
  function saveDraft(draft: { industry: string; pain: string; note: string }): void {
    try {
      window.sessionStorage.setItem("fde_try_draft_v1", JSON.stringify(draft))
    } catch {
      // 隐私模式下忽略 storage 写入失败
    }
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
          <a className="primary-button" href={`#register?entry=${ROLE_REGISTER_ENTRY[role]}`}>立即注册</a>
        </div>
      </header>

      <div className="tab-bar" role="tablist" aria-label="选择体验角色">
        {ROLE_TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={role === tab.key}
            className={role === tab.key ? "primary-button" : "secondary-button"}
            onClick={() => switchRole(tab.key)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {role === "enterprise" ? <TryEnterpriseDiag /> : null}
      {role === "founder" ? <TryFounderWizard onDraftReady={saveDraft} /> : null}
      {role === "deliverer" ? <TryDelivererConsole /> : null}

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
