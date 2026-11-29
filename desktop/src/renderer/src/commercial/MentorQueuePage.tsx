import { useCallback, useEffect, useRef, useState } from "react"

import { ApiClientError } from "../api/client"
import { useAuth } from "../auth/AuthProvider"

/**
 * M3 候选 5（C2 批次，§7-2 拍板）：导师训练队列页（#mentor/queue）。
 *
 * 只读消费单端点 `GET /api/v1/commercial/mentor/queue`（非导师 403
 * mentor_required → 呈现「非导师」空态，不报错）。零角色新增：导师身份
 * 由服务端单一权威推导（R3 主分层/兼任 ∧ 已认证），本页零本地判定。
 * 教学案例卡片复用派单池十二字段白名单列（dispatch-* 既有样式，零新 CSS）。
 */

interface MentorIdentity {
  via: string
  certified: boolean
  assignment?: { id: string; source_uri: string } | null
}

export function isMentorIdentity(value: unknown): value is MentorIdentity {
  if (typeof value !== "object" || value === null) return false
  const row = value as Record<string, unknown>
  return typeof row.via === "string" && typeof row.certified === "boolean"
}

interface TraineeRow {
  id: string
  user_id: string
  trainee_display_name: string
  purchased_at: string | null
  valid_until: string | null
  expired: boolean
  note: string | null
}

export function isTraineeRow(value: unknown): value is TraineeRow {
  if (typeof value !== "object" || value === null) return false
  const row = value as Record<string, unknown>
  return typeof row.id === "string" && typeof row.user_id === "string"
}

/** 教学案例＝派单池十二字段白名单子集（列呈现用；与服务端白名单同源）。 */
interface TeachingCaseRow {
  id: string
  package_code: string
  scope_summary: string | null
  client_code: string | null
  client_city: string | null
  onsite_required: boolean
  deadline: string | null
  dispatch_status: string
}

export function isTeachingCaseRow(value: unknown): value is TeachingCaseRow {
  if (typeof value !== "object" || value === null) return false
  const row = value as Record<string, unknown>
  return (
    typeof row.id === "string" &&
    typeof row.package_code === "string" &&
    typeof row.dispatch_status === "string"
  )
}

const VIA_LABELS: Record<string, string> = {
  main_role: "主分层（交付者）",
  assignment: "兼任聘任",
}

const ONSITE_LABELS: Record<string, string> = {
  required: "需到场",
  not_required: "无需到场",
}

export function MentorQueuePage() {
  const { apiRequest } = useAuth()
  const [identity, setIdentity] = useState<MentorIdentity | null>(null)
  const [trainees, setTrainees] = useState<TraineeRow[]>([])
  const [cases, setCases] = useState<TeachingCaseRow[]>([])
  const [loading, setLoading] = useState(true)
  const [notMentor, setNotMentor] = useState(false)
  const [error, setError] = useState("")
  const requestSequence = useRef(0)

  const load = useCallback(() => {
    const sequence = ++requestSequence.current
    setLoading(true)
    setError("")
    apiRequest<unknown>("/api/v1/commercial/mentor/queue", { method: "GET" })
      .then((payload) => {
        if (sequence !== requestSequence.current) return
        const body = (payload as { data?: unknown })?.data ?? payload
        const record = (body ?? {}) as Record<string, unknown>
        setIdentity(
          isMentorIdentity(record.identity) ? record.identity : null
        )
        setTrainees(
          Array.isArray(record.trainees) ? record.trainees.filter(isTraineeRow) : []
        )
        setCases(
          Array.isArray(record.teaching_cases)
            ? record.teaching_cases.filter(isTeachingCaseRow)
            : []
        )
        setNotMentor(false)
      })
      .catch((caught: unknown) => {
        if (sequence !== requestSequence.current) return
        if (
          caught instanceof ApiClientError &&
          caught.code === "mentor_required"
        ) {
          setNotMentor(true)
          setIdentity(null)
          setTrainees([])
          setCases([])
          return
        }
        setError(
          caught instanceof ApiClientError ? caught.message : "导师队列加载失败，请稍后重试。"
        )
      })
      .finally(() => {
        if (sequence === requestSequence.current) setLoading(false)
      })
  }, [apiRequest])

  useEffect(() => {
    load()
  }, [load])

  return (
    <section className="page" aria-label="导师队列">
      <header className="page-header">
        <div>
          <h1>导师队列</h1>
          <p className="page-subtitle">
            陪跑学员与教学案例（只读视图）；身份由服务端推导（交付者分层/兼任 ＋ 已认证）。
          </p>
        </div>
        <button className="secondary-button" type="button" onClick={load}>
          刷新
        </button>
      </header>

      {loading ? <p className="muted">加载中…</p> : null}
      {error ? (
        <p className="error-text" role="alert">
          {error}
        </p>
      ) : null}
      {notMentor && !loading ? (
        <p className="muted">
          当前账号不是导师。导师身份由平台侧授予（交付者分层或书面兼任 ＋ 认证），
          授予后本页自动可用。
        </p>
      ) : null}

      {identity ? (
        <div className="dispatch-package-card">
          <div className="dispatch-package-summary">
            <strong>我的导师身份</strong>
            <span className="muted">
              {VIA_LABELS[identity.via] || identity.via} · 已认证
              {identity.assignment?.source_uri ? ` · 依据 ${identity.assignment.source_uri}` : ""}
            </span>
          </div>
        </div>
      ) : null}

      {identity ? (
        <>
          <div className="dispatch-package-card">
            <div className="dispatch-package-summary">
              <strong>陪跑学员</strong>
              <span className="muted">
                现行陪跑权益行（平台队列；学员归属分配由平台侧运营）。
              </span>
            </div>
            {trainees.length === 0 ? (
              <p className="muted">暂无现行陪跑学员。</p>
            ) : (
              <ul className="dispatch-package-list">
                {trainees.map((trainee) => (
                  <li key={trainee.id} className="dispatch-package-card">
                    <div className="dispatch-package-summary">
                      <strong>{trainee.trainee_display_name || trainee.user_id}</strong>
                      <span className="muted">
                        {trainee.purchased_at
                          ? `购于 ${trainee.purchased_at.slice(0, 10)}`
                          : ""}
                        {trainee.valid_until
                          ? ` · 陪跑至 ${trainee.valid_until.slice(0, 10)}`
                          : " · 长期"}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="dispatch-package-card">
            <div className="dispatch-package-summary">
              <strong>教学案例</strong>
              <span className="muted">
                平台授权给你的只读交付包（audit 席位）；案例只显示代号，不显示客户真名。
              </span>
            </div>
            {cases.length === 0 ? (
              <p className="muted">暂无授权教学案例；平台授予后出现在这里。</p>
            ) : (
              <ul className="dispatch-package-list">
                {cases.map((row) => (
                  <li key={row.id} className="dispatch-package-card">
                    <div className="dispatch-package-summary">
                      <strong>{row.package_code}</strong>
                      <span>{row.scope_summary || "（无范围摘要）"}</span>
                      <span className="muted">
                        {row.client_code || "—"}
                        {row.client_city ? ` · ${row.client_city}` : ""}
                        {row.deadline ? ` · 截止 ${row.deadline.slice(0, 10)}` : ""}
                      </span>
                      <span className="muted">
                        {row.onsite_required ? ONSITE_LABELS.required : ONSITE_LABELS.not_required}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      ) : null}
    </section>
  )
}
