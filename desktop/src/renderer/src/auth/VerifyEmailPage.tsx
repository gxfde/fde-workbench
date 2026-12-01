import { useEffect, useState } from "react"

import type { BridgeResult } from "../../../shared/contracts"

/**
 * 邮箱验证结果页（**公开面**：未登录可达）。
 *
 * 注册漏斗体验缺口③（行动清单 2026-11-30）：验证邮件里的链接是后端构造的
 * 路径形式 `/verify-email?token=…`（`registration/service.py:387` 单一契约），
 * 由 `main.tsx` 桥接成本页的 hash 路由；本页只读消费结果——令牌仍由后端
 * `POST /api/v1/registrations/verify` 一次性消费，前端不打印、不持久化令牌，
 * 「前往登录」回跳链接不携带令牌。
 *
 * 走 `window.fde.api.request` 直连而不经 api client——api client 无会话即
 * 抛 ``authentication_required``，而验证入口本就是免鉴权入口（公开面）。
 */

interface VerifyEmailResult {
  user_id: string
  username: string
  registration_state: string
}

const VERIFY_URL = "/api/v1/registrations/verify"

/**
 * 路径→hash 桥接（main.tsx 挂载前调用）：邮件链接路径形式落 SPA 后改写为
 * hash 路由；path+query 从地址栏清除（token 不留浏览器历史）。返回是否命中。
 */
export function bridgeVerifyEmailPath(pathname: string, search: string): boolean {
  if (!pathname.endsWith("/verify-email")) return false
  const token = new URLSearchParams(search).get("token") ?? ""
  window.history.replaceState(null, "", pathname)
  if (token) window.location.hash = `#/verify-email/${encodeURIComponent(token)}`
  return true
}

export function VerifyEmailPage({ verifyToken }: { verifyToken: string }) {
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState("")
  const [resultState, setResultState] = useState<VerifyEmailResult | null>(null)

  useEffect(() => {
    let cancelled = false
    async function consume(): Promise<void> {
      try {
        const result = await window.fde.api.request<VerifyEmailResult>(
          VERIFY_URL,
          { method: "POST", accessToken: "", body: { token: verifyToken } },
        )
        if (cancelled) return
        if (!result.ok) {
          setError(result.error.message)
          return
        }
        const payload = result.data
        if (payload.status !== 200 || !payload.data) {
          setError(payload.error?.message ?? "验证失败，请稍后重试。")
          return
        }
        setResultState(payload.data)
      } catch (caught) {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : "验证失败，请稍后重试。")
        }
      } finally {
        if (!cancelled) setBusy(false)
      }
    }
    void consume()
    return () => {
      cancelled = true
    }
  }, [verifyToken])

  return (
    <section className="page" aria-label="邮箱验证">
      <header className="page-heading">
        <div>
          <p className="eyebrow">企业自助</p>
          <h1>邮箱验证</h1>
        </div>
      </header>
      {busy ? <p className="muted">正在验证…</p> : null}
      {!busy && error ? (
        <>
          <p role="alert" className="form-error banner">{error}</p>
          <p className="muted">
            请回到注册页重新提交，或联系平台管理员。<a href="#enterprise-register">返回注册</a>
          </p>
        </>
      ) : null}
      {!busy && resultState ? (
        <>
          <p role="status" className="notice">
            {resultState.registration_state === "active"
              ? "邮箱验证成功，账号已激活。"
              : "邮箱已验证；该账号提交的是审核制入口，请等待平台管理员审核通过后再登录。"}
          </p>
        </>
      ) : null}
      {!busy ? (
        <p className="muted">
          <a href="#login">前往登录</a>
        </p>
      ) : null}
    </section>
  )
}
