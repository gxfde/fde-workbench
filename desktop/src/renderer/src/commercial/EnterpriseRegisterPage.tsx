import { useEffect, useState, type FormEvent } from "react"

import { normalizeAndCheckUscc } from "./uscc"
import type { ApiResponse } from "../../../shared/contracts"

/**
 * 四入口统一注册页（**公开面**：未登录可达；兼容旧 `#enterprise-register`）。
 *
 * 走 `window.fde.api.request` 直连而不经 api client——api client 无会话即
 * 抛 ``authentication_required``，而注册入口本就是免鉴权入口（服务端按
 * 来源 IP 限流）。
 *
 * 严格守则：
 * 1. 挂载期零探测请求（提交前不发请求）。
 * 2. 消费 `POST /api/v1/auth/register/<entry>`（201）及 `verification_email: "sent" | "failed"`。
 * 3. `partner` 的 `intake` 严格闭集 `{ org_name, region_name }`（市代/省代意向拼入 `region_name`）。
 * 4. `POST /api/v1/auth/registrations/resend`（202）带 60 秒前端冷却，防触发同 IP 日限流桶。
 */

export type RegistrationEntry = "enterprise" | "founder" | "deliverer" | "partner"

interface RegistrationResult {
  user_id: string
  username: string
  email?: string
  entry?: RegistrationEntry
  subject_key?: string
  quota_created?: boolean
  quota_state?: string | null
  registration_state: string
  verification_email?: "sent" | "failed"
}

interface EnterpriseRegisterPageProps {
  initialEntry?: RegistrationEntry
}

const RESEND_URL = "/api/v1/auth/registrations/resend"
const RESEND_COOLDOWN_SECONDS = 60

// 区域合作商（partner）按 sec 评审「入口默认置后」排在最后
const ENTRY_META: Array<{
  entry: RegistrationEntry
  label: string
  heading: string
  subtitle: string
}> = [
  {
    entry: "enterprise",
    label: "企业客户",
    heading: "企业注册",
    subtitle: "一个主体一份免费诊断额度；企业名称可用代号登记，统一社会信用代码仅用于主体验重防重领额度、不对外公开。",
  },
  {
    entry: "founder",
    label: "创业者（拉单）",
    heading: "创业者注册",
    subtitle: "注册并验证邮箱后即可登录工作台，正式报备商机；归属保护期经企业确认 → 平台确权 → 设定保护期三步后生效（30 天，自设定起算）。",
  },
  {
    entry: "deliverer",
    label: "交付者（接单）",
    heading: "交付者注册",
    subtitle: "注册并验证邮箱即可登录；接单前的资质审核在提交 1 份能力自证之后由人工处理。",
  },
  {
    entry: "partner",
    label: "区域合作商（市代/省代）",
    heading: "区域合作商注册",
    subtitle: "市代与省代统一由此登记意向级别与区域，注册并验证邮箱即可登录；正式授牌前的资质审核在提交自证之后进行。",
  },
]

export function EnterpriseRegisterPage({ initialEntry = "enterprise" }: EnterpriseRegisterPageProps) {
  const [entry, setEntry] = useState<RegistrationEntry>(initialEntry)
  const [displayName, setDisplayName] = useState("")
  const [subjectKey, setSubjectKey] = useState("")
  const [username, setUsername] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [problemDescription, setProblemDescription] = useState("")
  const [partnerTier, setPartnerTier] = useState<"市代" | "省代">("市代")
  const [partnerRegion, setPartnerRegion] = useState("")
  const [partnerOrgName, setPartnerOrgName] = useState("")
  const [agreedPrivacy, setAgreedPrivacy] = useState(false)
  const [tryDraftTip, setTryDraftTip] = useState("")

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [emailFailed, setEmailFailed] = useState(false)
  const [registeredUsername, setRegisteredUsername] = useState("")
  const [resendBusy, setResendBusy] = useState(false)
  const [resendCooldown, setResendCooldown] = useState(0)

  useEffect(() => {
    setEntry(initialEntry)
  }, [initialEntry])

  useEffect(() => {
    try {
      const raw = window.sessionStorage.getItem("fde_try_draft_v1")
      if (!raw) return
      const parsed = JSON.parse(raw) as { industry?: string; pain?: string; note?: string }
      if (parsed.industry || parsed.pain) {
        const parts = [parsed.industry, parsed.pain, parsed.note].filter(Boolean)
        setTryDraftTip(`已带入你刚才在体验中心演练的意向信息（${parts.join(" · ")}），注册完成后可直接在工作台报备锁客。`)
      }
    } catch {
      // 忽略无效草稿
    }
  }, [])

  useEffect(() => {
    if (resendCooldown <= 0) return
    const timer = window.setTimeout(() => {
      setResendCooldown((prev) => (prev > 1 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearTimeout(timer)
  }, [resendCooldown])

  const currentMeta = ENTRY_META.find((item) => item.entry === entry) ?? ENTRY_META[0]

  function switchEntry(next: RegistrationEntry): void {
    setEntry(next)
    setError("")
    setNotice("")
    setEmailFailed(false)
  }

  async function submit(event: FormEvent): Promise<void> {
    event.preventDefault()
    if (busy) return
    if (!agreedPrivacy) {
      setError("请先阅读并勾选同意《隐私说明》后再提交注册。")
      return
    }
    setBusy(true)
    setError("")
    setNotice("")
    setEmailFailed(false)

    const body: Record<string, unknown> = {
      username,
      display_name: displayName,
      password,
      email,
    }

    if (entry === "enterprise") {
      const checked = normalizeAndCheckUscc(subjectKey)
      if ("problem" in checked) {
        setError(checked.problem)
        setBusy(false)
        return
      }
      const normalizedKey = checked.key
      setSubjectKey(normalizedKey)
      body.subject_key = normalizedKey
      body.problem_description = problemDescription
    } else if (entry === "partner") {
      const regionText = partnerRegion.trim()
      if (!regionText) {
        setError("请填写意向区域（例如：广东省广州市）。")
        setBusy(false)
        return
      }
      // 严守后端 partner intake 闭集：{ org_name, region_name }
      const intake: Record<string, string> = {
        region_name: `${partnerTier} · ${regionText}`,
      }
      if (partnerOrgName.trim()) {
        intake.org_name = partnerOrgName.trim()
      }
      body.intake = intake
    }

    try {
      const result = await window.fde.api.request<RegistrationResult>(
        `/api/v1/auth/register/${entry}`,
        {
          method: "POST",
          accessToken: "",
          body,
        },
      )
      if (!result.ok) {
        setError(result.error.message)
        return
      }
      const payload: ApiResponse<RegistrationResult> = result.data
      if ((payload.status !== 201 && payload.status !== 200) || !payload.data) {
        if (payload.status === 429 || payload.error?.code === "registration_rate_limited") {
          setError(
            "当前网络地址今日注册次数已达上限。可切换手机热点重试，或改走官网人工初诊通道（https://fde18.com/contact/）由我们 1 个工作日内协助开通。",
          )
        } else {
          setError(payload.error?.message ?? "注册失败，请稍后重试。")
        }
        return
      }
      const created = payload.data
      setRegisteredUsername(created.username)
      const subjectPart = created.subject_key ? `，主体 ${created.subject_key}` : ""
      const reviewPart =
        entry === "deliverer" || entry === "partner"
          ? "验证邮箱后即可直接登录工作台；接单或正式授牌前的资质审核在提交自证材料后由人工处理。"
          : ""
      if (created.verification_email === "failed") {
        setEmailFailed(true)
        setNotice(
          `账号 ${created.username}${subjectPart} 已创建，但验证邮件暂时发送失败。` +
            "完成邮箱验证前该账号不可登录，请点击下方「重发验证邮件」重试。",
        )
      } else {
        setNotice(
          `注册成功：账号 ${created.username}${subjectPart}。` +
            "验证邮件已发送到登记邮箱，完成邮箱验证前该账号不可登录（10 分钟内未收到请检查垃圾箱，或点击下方「重发验证邮件」）。" +
            reviewPart,
        )
      }
      setPassword("")
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setBusy(false)
    }
  }

  async function handleResend(): Promise<void> {
    if (resendBusy || resendCooldown > 0 || !registeredUsername) return
    setResendBusy(true)
    setError("")
    try {
      const result = await window.fde.api.request<{ status: string }>(RESEND_URL, {
        method: "POST",
        accessToken: "",
        body: { username: registeredUsername },
      })
      if (!result.ok) {
        setError(result.error.message)
        return
      }
      const payload = result.data
      if (payload.status !== 202 && payload.status !== 200) {
        setError(payload.error?.message ?? "重发验证邮件失败，请稍后重试。")
        return
      }
      setEmailFailed(false)
      setNotice("重发请求已受理，请查收登记邮箱（如未收到请检查垃圾箱）。")
      setResendCooldown(RESEND_COOLDOWN_SECONDS)
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setResendBusy(false)
    }
  }

  return (
    <section className="page enterprise-register-page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">自助注册</p>
          <h1>{currentMeta.heading}</h1>
          <p>{currentMeta.subtitle}</p>
        </div>
        <div className="form-actions">
          <a className="secondary-button" href="https://fde18.com/" target="_blank" rel="noopener noreferrer">返回官网</a>
          <a className="secondary-button" href="#try">先免登录体验</a>
          <a className="secondary-button" href="#projects">返回登录</a>
        </div>
      </header>

      {tryDraftTip ? <p className="notice">{tryDraftTip}</p> : null}

      <div className="tab-bar" role="tablist" aria-label="选择注册身份">
        {ENTRY_META.map((item) => (
          <button
            key={item.entry}
            type="button"
            role="tab"
            aria-selected={entry === item.entry}
            className={entry === item.entry ? "primary-button" : "secondary-button"}
            onClick={() => switchEntry(item.entry)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {error ? <p role="alert" className="form-error banner">{error}</p> : null}
      {notice ? (
        <div role="status" className={emailFailed ? "form-error banner" : "notice"}>
          <p>{notice}</p>
          {registeredUsername ? (
            <div className="form-actions">
              <button
                type="button"
                className="secondary-button"
                disabled={resendBusy || resendCooldown > 0}
                onClick={() => void handleResend()}
              >
                {resendBusy
                  ? "正在重发…"
                  : resendCooldown > 0
                    ? `重发验证邮件（${resendCooldown}s）`
                    : "重发验证邮件"}
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      <form onSubmit={submit} className="extension-stack">
        <label className="field">
          <span>{entry === "enterprise" ? "企业名称（代号）" : "姓名或称呼"}</span>
          <input value={displayName} onChange={(event) => setDisplayName(event.target.value)} required />
        </label>

        {entry === "enterprise" ? (
          <label className="field">
            <span>统一社会信用代码</span>
            <input
              value={subjectKey}
              onChange={(event) => setSubjectKey(event.target.value)}
              required
              placeholder="18 位；不含 I / O / S / V / Z"
              maxLength={24}
            />
          </label>
        ) : null}

        {entry === "partner" ? (
          <>
            <label className="field">
              <span>意向合作级别</span>
              <select
                value={partnerTier}
                onChange={(event) => setPartnerTier(event.target.value as "市代" | "省代")}
              >
                <option value="市代">市代（市级区域合作商）</option>
                <option value="省代">省代（省级区域合作商）</option>
              </select>
            </label>
            <label className="field">
              <span>意向区域</span>
              <input
                value={partnerRegion}
                onChange={(event) => setPartnerRegion(event.target.value)}
                required
                placeholder="例如：广东省广州市"
              />
            </label>
            <label className="field">
              <span>机构名称（可选）</span>
              <input
                value={partnerOrgName}
                onChange={(event) => setPartnerOrgName(event.target.value)}
                placeholder="个人申请可留空"
              />
            </label>
          </>
        ) : null}

        <label className="field">
          <span>账号</span>
          <input value={username} onChange={(event) => setUsername(event.target.value)} required autoComplete="username" placeholder="用于登录系统的用户名，例如 zhangsan_2026" />
        </label>
        <label className="field">
          <span>邮箱</span>
          <input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            autoComplete="email"
            placeholder="用于接收邮箱验证邮件"
          />
        </label>
        <label className="field">
          <span>密码</span>
          <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required autoComplete="new-password" />
        </label>

        {entry === "enterprise" ? (
          <label className="field">
            <span>要解决的业务问题</span>
            <textarea value={problemDescription} onChange={(event) => setProblemDescription(event.target.value)} required />
          </label>
        ) : null}

        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={agreedPrivacy}
            onChange={(event) => setAgreedPrivacy(event.target.checked)}
          />
          <span>
            我已阅读并同意{" "}
            <a href="https://fde18.com/privacy/" target="_blank" rel="noopener noreferrer">
              《隐私说明》
            </a>
            ，知悉登记信息仅用于账号开通与服务联系，不做营销、不向第三方提供。
          </span>
        </label>

        <div className="form-actions">
          <button className="primary-button" type="submit" disabled={busy}>
            {busy ? "正在提交…" : "提交注册"}
          </button>
        </div>
      </form>
    </section>
  )
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "注册失败，请稍后重试。"
}
