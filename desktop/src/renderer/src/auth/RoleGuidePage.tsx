import { useEffect } from "react"

import type { UserDto } from "../../../shared/contracts"
import { useAuth } from "./AuthProvider"

/**
 * R3·B-5（2026-12-05 拍板「按角色首屏」）：注册后第一屏引导。
 *
 * 只对 **viewer 档且带注册入口** 的账号生效（企业 project_lead / 平台侧
 * 不导入，默认工作台零变化；不改角色矩阵——红线⑤）。CTA 全部**诚实可达**：
 * - founder：免费诊断（diag 域外链）／沙盘演练（#try/founder）／正式报备走人工通道
 *   （报备权限未对 viewer 开放——诚实声明，不承诺自助入口）
 * - deliverer：看任务池沙盘（#try/deliverer）／能力自证自助入口本期未开放
 *   （定向审计确认 #dispatch/profiles 为 admin 控制台——人工通道声明）
 * - partner：#partner/operations 自助真实可用（我的申请＋自证申请）
 *
 * 首屏导入规则（``shouldAutoGuide``）：仅登录落地的空 hash 触发一次，
 * 且 sessionStorage 打点后不再自动导入——之后手动去任何页面都不拦截。
 */

const AUTO_GUIDE_ENTRIES = new Set(["founder", "deliverer", "partner"])

export const GUIDE_SEEN_KEY = "fde_guide_seen_v1"

export function markGuideSeen(): void {
  try {
    sessionStorage.setItem(GUIDE_SEEN_KEY, "1")
  } catch {
    // sessionStorage 不可用（隐私模式等）⇒ 跳过打点，引导仅本次会话失效不保证
  }
}

export function hasGuideSeen(): boolean {
  try {
    return sessionStorage.getItem(GUIDE_SEEN_KEY) !== null
  } catch {
    return false
  }
}

export function shouldAutoGuide(
  user: Pick<UserDto, "role"> & { registrationEntry?: string | null },
  hash: string,
): boolean {
  if (user.role !== "viewer") return false
  const entry = user.registrationEntry ?? null
  if (entry === null || !AUTO_GUIDE_ENTRIES.has(entry)) return false
  if (hash !== "" && hash !== "#") return false
  return !hasGuideSeen()
}

interface GuideAction {
  title: string
  description: string
  href: string
  external?: boolean
}

function actionsForEntry(entry: string): GuideAction[] {
  if (entry === "founder") {
    return [
      {
        title: "先跑一次免费诊断",
        description: "不吃注册额度：给一家目标企业跑「政策补贴测算＋痛点问卷」，拿到第一手破冰材料。",
        href: "https://diag.fde18.com/#diagnostics",
        external: true,
      },
      {
        title: "沙盘演练：报备 → 确权 → 分账",
        description: "5 步走完创业者的完整流程，看清标准一期试点单（合同额 ¥55,000）里拉单席位怎么算。",
        href: "#try/founder",
      },
      {
        title: "正式报备商机",
        description: "报备权限按主体逐户开通，本期未对注册账号自助开放——请联系平台确认你的主体与首单。",

        href: "https://fde18.com/contact/",
        external: true,
      },
    ]
  }
  if (entry === "deliverer") {
    return [
      {
        title: "看接单长什么样",
        description: "接单池沙盘＋仿真项目面板：任务清单、G1–G9 门禁进度、交付物清单，先熟悉再接真单。",
        href: "#try/deliverer",
      },
      {
        title: "能力自证（人工通道）",
        description: "能力档案自助入口本期未开放：请联系平台提交 1 份过往交付案例或能力自证，人工审核通过后进入平台交付任务池（试点单池）。",
        href: "https://fde18.com/contact/",
        external: true,
      },
    ]
  }
  return [
    {
      title: "我的申请与自证（自助）",
      description: "区域伙伴运营台：提交/查看合作申请与自证申请，查看阶梯目录与售卖闸状态徽标。",
      href: "#partner/operations",
    },
    {
      title: "席位与区域开通",
      description: "本期不提供自助购买——联系平台按区域能级以经复核的书面材料办理。",
      href: "https://fde18.com/contact/",
      external: true,
    },
  ]
}

const ENTRY_LABELS: Record<string, string> = {
  founder: "创业者（拉单）",
  deliverer: "交付工程师（接单）",
  partner: "区域合作商（市代 / 省代）",
}

export function RoleGuidePage(): React.ReactElement {
  const { user } = useAuth()
  const entry = user?.registrationEntry ?? ""
  useEffect(() => {
    markGuideSeen()
  }, [])

  const actions = actionsForEntry(entry)
  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="guide-title">
        <p className="eyebrow">登录成功 · 下一步</p>
        <h1 id="guide-title">
          {ENTRY_LABELS[entry] ?? "欢迎"}——第一件可做的事
        </h1>
        <ul className="dispatch-package-list">
          {actions.map((action) => (
            <li key={action.title} className="dispatch-package-card">
              <div className="dispatch-package-summary">
                <strong>{action.title}</strong>
                <span>{action.description}</span>
              </div>
              {action.external ? (
                <a
                  className="primary-button"
                  href={action.href}
                  target="_blank"
                  rel="noreferrer"
                >
                  前往（新窗口）
                </a>
              ) : (
                <a className="primary-button" href={action.href}>
                  前往
                </a>
              )}
            </li>
          ))}
        </ul>
        <div className="form-actions">
          <a href="#projects">进入项目工作台</a>
          <a href="#try">免登录体验中心</a>
        </div>
      </section>
    </main>
  )
}
