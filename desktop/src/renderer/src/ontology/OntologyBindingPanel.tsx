import { useCallback, useEffect, useRef, useState } from "react"

import { ApiClientError } from "../api/client"
import { useAuth } from "../auth/AuthProvider"
import { Loading } from "../components/ui"

// 本体绑定面板（integrations 侧 §5.2 消费面）：
// - 列出当前项目的本体绑定（通常仅一条 active）
// - 升级状态感知：binding.status == upgrade_pending 或 pending_upgrades 有 proposed
//   项时显示 banner，避免 Agent 在过渡版本下执行 Action（§5.2 升级感知预检）
// - 按需拉取血缘数据（GET .../lineage），不自动加载（血缘请求代价较高）
// - 血缘两段：
//   · definition_lineage＝**版本级单对象**（变更集 → 审批链 → 证据指针）
//   · instance_lineage＝数组（数据源 → 对象类型 → 字段映射），行内展开字段表
// 契约真身：server/src/fde_api/integrations/routes.py（GET .../lineage）
//           → ontology-service routers/grounding_lineage.py

interface UpgradeDto {
  id: string
  from_version_id: string
  to_version_id: string
  to_version: string
  diff_summary: string
  status: "proposed" | "approved" | "rejected"
  proposed_by_user_id: string
  approved_by_user_id: string | null
  acted_at: string | null
  created_at?: string
}

interface BindingDto {
  id: string
  ontology_id: string
  pinned_version_id: string
  pinned_version: string
  binding_role: string
  status: "active" | "upgrade_pending" | "retired"
  bound_by_user_id: string
  approved_by_user_id: string | null
  created_at: string
  updated_at: string
  pending_upgrades: UpgradeDto[]
}

interface ApprovalDto {
  role: string
  approver_user_id: string
  decision: string
  decided_at: string
}

interface EvidenceRefDto {
  id: string
  project_id: string | null
  evidence_id: string
  target_entity_type: string | null
  target_entity_id: string | null
}

// 定义血缘＝**版本级单对象**（真身：ontology-service
// `routers/grounding_lineage.py` 的 `definition_lineage` 字典）——变更集、
// 创建人、发布人、审批回执与证据指针都在这一个对象里，**不是数组**
// （此前误声明为数组会渲染崩溃，已按真契约改正）。
interface DefinitionLineageDto {
  ontology_id: string
  version: string
  snapshot_sha256: string | null
  source_change_set_id: string | null
  created_by_user_id: string | null
  captured_from: string | null
  published_by_user_id: string | null
  published_at: string
  approvals: ApprovalDto[]
  evidence_refs: EvidenceRefDto[]
}

interface PropertyLineageDto {
  data_type: string | null
  required: boolean
  source_field: string | null
  transform: string | null
  mask_strategy: string | null
  source_location: string | null
}

interface InstanceLineageItem {
  object_type_key: string
  binding_key: string | null
  data_source_key: string | null
  ds_kind: string | null
  credential_handle_scheme: string | null
  read_only: boolean
  external_table: string | null
  external_pk: string | null
  filter_expr: string | null
  lineage_note: string | null
  properties: Record<string, PropertyLineageDto>
  last_quality_summary: unknown | null
}

interface LineageDto {
  ontology_id: string
  ontology_version_id: string
  version: string
  definition_lineage: DefinitionLineageDto
  instance_lineage: InstanceLineageItem[]
  instance_ref_trace?: unknown
}

// ── 契约归一（纯函数·可测） ────────────────────────────────────────────────
// 真契约：definition_lineage＝**版本级单对象**；instance_lineage＝数组。
// 归一化的理由：本面板初版把 definition_lineage 误声明成数组（按文档注释
// 想当然），渲染期直接崩——归一层把「形状不符」变成「显式降级」而不是白屏，
// 并让形状契约可被单测钉住（面板首屏崩＝用户看不到任何血缘信息）。

function str(value: unknown): string {
  return typeof value === "string" ? value : ""
}

function strOrNull(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function normalizeDefinitionLineage(raw: unknown): DefinitionLineageDto {
  const empty: DefinitionLineageDto = {
    ontology_id: "",
    version: "",
    snapshot_sha256: null,
    source_change_set_id: null,
    created_by_user_id: null,
    captured_from: null,
    published_by_user_id: null,
    published_at: "",
    approvals: [],
    evidence_refs: [],
  }
  // 真契约＝单对象；数组形态（历史误声明）取首项兜底，不崩。
  const source = Array.isArray(raw) ? raw[0] : raw
  if (!isRecord(source)) return empty
  return {
    ontology_id: str(source.ontology_id),
    version: str(source.version),
    snapshot_sha256: strOrNull(source.snapshot_sha256),
    source_change_set_id: strOrNull(source.source_change_set_id),
    created_by_user_id: strOrNull(source.created_by_user_id),
    captured_from: strOrNull(source.captured_from),
    published_by_user_id: strOrNull(source.published_by_user_id),
    published_at: str(source.published_at),
    approvals: Array.isArray(source.approvals)
      ? source.approvals.filter(isRecord).map((item) => ({
          role: str(item.role),
          approver_user_id: str(item.approver_user_id),
          decision: str(item.decision),
          decided_at: str(item.decided_at),
        }))
      : [],
    evidence_refs: Array.isArray(source.evidence_refs)
      ? source.evidence_refs.filter(isRecord).map((item) => ({
          id: str(item.id),
          project_id: strOrNull(item.project_id),
          evidence_id: str(item.evidence_id),
          target_entity_type: strOrNull(item.target_entity_type),
          target_entity_id: strOrNull(item.target_entity_id),
        }))
      : [],
  }
}

function normalizeInstanceLineage(raw: unknown): InstanceLineageItem[] {
  if (!Array.isArray(raw)) return []
  return raw.filter(isRecord).map((item) => {
    const properties: Record<string, PropertyLineageDto> = {}
    if (isRecord(item.properties)) {
      for (const [key, value] of Object.entries(item.properties)) {
        if (!isRecord(value)) continue
        properties[key] = {
          data_type: strOrNull(value.data_type),
          required: value.required === true,
          source_field: strOrNull(value.source_field),
          transform: strOrNull(value.transform),
          mask_strategy: strOrNull(value.mask_strategy),
          source_location: strOrNull(value.source_location),
        }
      }
    }
    return {
      object_type_key: str(item.object_type_key),
      binding_key: strOrNull(item.binding_key),
      data_source_key: strOrNull(item.data_source_key),
      ds_kind: strOrNull(item.ds_kind),
      credential_handle_scheme: strOrNull(item.credential_handle_scheme),
      read_only: item.read_only === true,
      external_table: strOrNull(item.external_table),
      external_pk: strOrNull(item.external_pk),
      filter_expr: strOrNull(item.filter_expr),
      lineage_note: strOrNull(item.lineage_note),
      properties,
      last_quality_summary: item.last_quality_summary ?? null,
    }
  })
}

/** 血缘响应归一：形状不符返回 null（调用方显式提示，不白屏）。 */
export function normalizeLineage(raw: unknown): LineageDto | null {
  if (!isRecord(raw)) return null
  return {
    ontology_id: str(raw.ontology_id),
    ontology_version_id: str(raw.ontology_version_id),
    version: str(raw.version),
    definition_lineage: normalizeDefinitionLineage(raw.definition_lineage),
    instance_lineage: normalizeInstanceLineage(raw.instance_lineage),
    instance_ref_trace: raw.instance_ref_trace ?? null,
  }
}

const BINDING_STATUS_LABEL: Record<string, string> = {
  active: "生效中",
  upgrade_pending: "升级审批中",
  retired: "已停用",
}

const UPGRADE_STATUS_LABEL: Record<string, string> = {
  proposed: "待审批",
  approved: "已通过",
  rejected: "已否决",
}

// 升级状态颜色辅助（inline style 附加 CSS class 名）
function upgradeStatusClass(status: string): string {
  if (status === "proposed") return "badge-warning"
  if (status === "approved") return "badge-ok"
  if (status === "rejected") return "badge-error"
  return ""
}

function bindingStatusClass(status: string): string {
  if (status === "active") return "badge-ok"
  if (status === "upgrade_pending") return "badge-warning"
  if (status === "retired") return "badge-muted"
  return ""
}

function shortId(id: string | null | undefined): string {
  return id ? id.slice(0, 8) + "…" : "—"
}

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—"
  const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/)
  return m ? `${m[1]}-${m[2]}-${m[3]}` : iso
}

interface OntologyBindingPanelProps {
  projectId: string
  canManage: boolean
}

export function OntologyBindingPanel({ projectId, canManage: _canManage }: OntologyBindingPanelProps) {
  const { apiRequest } = useAuth()
  const bindingsBase = `/api/v1/projects/${encodeURIComponent(projectId)}/ontology-bindings`

  const [bindings, setBindings] = useState<BindingDto[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  // 血缘：按绑定 ID 存储；null = 未加载，"loading" = 加载中，LineageDto = 已加载
  const [lineageMap, setLineageMap] = useState<Record<string, LineageDto | "loading" | null>>({})
  const [lineageError, setLineageError] = useState<Record<string, string>>({})
  // 展开的实例血缘行（字段映射展开键）
  const [expandedInstKey, setExpandedInstKey] = useState<string | null>(null)

  const loadSeq = useRef(0)

  const load = useCallback(async () => {
    const seq = ++loadSeq.current
    setLoading(true)
    setError("")
    try {
      const data = await apiRequest<{ data: BindingDto[]; error: null }>(bindingsBase, { method: "GET" })
      if (seq !== loadSeq.current) return
      setBindings(data.data ?? [])
    } catch (err) {
      if (seq !== loadSeq.current) return
      setError(err instanceof ApiClientError ? err.message : "加载绑定列表失败。")
    } finally {
      if (seq === loadSeq.current) setLoading(false)
    }
  }, [apiRequest, bindingsBase])

  useEffect(() => { void load() }, [load])

  const loadLineage = useCallback(async (bindingId: string) => {
    // 已加载或加载中则跳过
    if (lineageMap[bindingId] != null) return
    setLineageMap((prev) => ({ ...prev, [bindingId]: "loading" }))
    setLineageError((prev) => ({ ...prev, [bindingId]: "" }))
    try {
      const data = await apiRequest<{ data: unknown; error: null }>(
        `${bindingsBase}/${encodeURIComponent(bindingId)}/lineage`,
        { method: "GET" },
      )
      const normalized = normalizeLineage(data.data)
      if (!normalized) {
        throw new ApiClientError(
          { code: "invalid_lineage_shape", message: "血缘响应格式异常（契约不符，已降级为空视图）。" },
          502,
        )
      }
      setLineageMap((prev) => ({ ...prev, [bindingId]: normalized }))
    } catch (err) {
      setLineageMap((prev) => ({ ...prev, [bindingId]: null }))
      setLineageError((prev) => ({
        ...prev,
        [bindingId]: err instanceof ApiClientError ? err.message : "血缘加载失败。",
      }))
    }
  }, [apiRequest, bindingsBase, lineageMap])

  if (loading) return <Loading />
  if (error) return <div className="notice notice-error">{error}</div>
  if (bindings.length === 0) {
    return (
      <section className="section-card" style={{ marginTop: 16 }}>
        <h3 style={{ marginBottom: 8 }}>本体绑定</h3>
        <p className="muted-text">当前项目尚未绑定本体版本。</p>
      </section>
    )
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20, marginTop: 16 }}>
      {bindings.map((b) => {
        const hasPendingUpgrade =
          b.status === "upgrade_pending" ||
          b.pending_upgrades.some((u) => u.status === "proposed")
        const lineage = lineageMap[b.id]
        const isLineageLoading = lineage === "loading"
        const lineageData = lineage !== "loading" && lineage != null ? lineage : null
        // 定义血缘＝版本级单对象（非数组）
        const def = lineageData ? lineageData.definition_lineage : null
        const lErr = lineageError[b.id] ?? ""

        return (
          <section key={b.id} className="section-card">
            {/* 升级感知 banner（§5.2 预检入口） */}
            {hasPendingUpgrade && (
              <div className="notice notice-warning" style={{ marginBottom: 12 }}>
                <strong>本体版本升级进行中</strong>
                　当前绑定版本 <code>{b.pinned_version || shortId(b.pinned_version_id)}</code> 存在待处理升级方案，
                Agent 执行 Action 前请确认目标版本。
              </div>
            )}

            {/* 绑定基本信息 */}
            <h3 style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              本体绑定
              <span className={`badge ${bindingStatusClass(b.status)}`}>
                {BINDING_STATUS_LABEL[b.status] ?? b.status}
              </span>
            </h3>
            <table className="prop-table" style={{ marginBottom: 12 }}>
              <tbody>
                <tr><th>本体 ID</th><td><code>{b.ontology_id}</code></td></tr>
                <tr><th>绑定版本</th><td><code>{b.pinned_version || b.pinned_version_id}</code></td></tr>
                <tr><th>版本 ID</th><td><code style={{ fontSize: 11 }}>{b.pinned_version_id}</code></td></tr>
                <tr><th>绑定角色</th><td>{b.binding_role}</td></tr>
                <tr><th>绑定时间</th><td>{fmtDate(b.created_at)}</td></tr>
                <tr><th>绑定者</th><td><code>{shortId(b.bound_by_user_id)}</code></td></tr>
              </tbody>
            </table>

            {/* 升级记录 */}
            {b.pending_upgrades.length > 0 && (
              <>
                <h4 style={{ margin: "12px 0 6px" }}>升级记录</h4>
                <table className="prop-table" style={{ marginBottom: 12 }}>
                  <thead>
                    <tr>
                      <th>目标版本</th>
                      <th>状态</th>
                      <th>提议人</th>
                      <th>审批人</th>
                      <th>操作时间</th>
                    </tr>
                  </thead>
                  <tbody>
                    {b.pending_upgrades.map((u) => (
                      <tr key={u.id}>
                        <td><code>{u.to_version || shortId(u.to_version_id)}</code></td>
                        <td><span className={`badge ${upgradeStatusClass(u.status)}`}>{UPGRADE_STATUS_LABEL[u.status] ?? u.status}</span></td>
                        <td><code>{shortId(u.proposed_by_user_id)}</code></td>
                        <td><code>{shortId(u.approved_by_user_id ?? undefined)}</code></td>
                        <td>{fmtDate(u.acted_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}

            {/* 血缘加载触发器 */}
            {lineage == null && !lErr && (
              <button
                className="btn btn-secondary"
                style={{ marginBottom: 8 }}
                onClick={() => void loadLineage(b.id)}
              >
                查看数据血缘
              </button>
            )}
            {lErr && (
              <div className="notice notice-error" style={{ marginBottom: 8 }}>
                {lErr}
                <button className="btn btn-sm" style={{ marginLeft: 8 }} onClick={() => {
                  setLineageMap((prev) => ({ ...prev, [b.id]: null }))
                  setLineageError((prev) => ({ ...prev, [b.id]: "" }))
                  void loadLineage(b.id)
                }}>重试</button>
              </div>
            )}
            {isLineageLoading && <Loading />}

                {/* 血缘数据：definition lineage（版本级单对象：变更集 → 审批链 → 证据指针） */}
                {lineageData && def && (
                  <>
                    <h4 style={{ margin: "12px 0 6px" }}>
                      定义血缘
                      <span className="hint" style={{ marginLeft: 8, fontWeight: "normal", fontSize: 12 }}>
                        （变更集 → 审批链 → 证据指针）
                      </span>
                    </h4>
                    <table className="prop-table" style={{ marginBottom: 12 }}>
                      <tbody>
                        <tr><th>本体版本</th><td><code>{def.version}</code></td></tr>
                        <tr>
                          <th>快照 sha256</th>
                          <td><code style={{ fontSize: 11, wordBreak: "break-all" }}>{def.snapshot_sha256 ?? "—"}</code></td>
                        </tr>
                        <tr><th>变更集</th><td><code>{def.source_change_set_id ?? "—"}</code></td></tr>
                        <tr><th>变更集创建者</th><td><code>{shortId(def.created_by_user_id)}</code></td></tr>
                        <tr><th>候选来源</th><td>{def.captured_from ?? "—"}</td></tr>
                        <tr><th>发布人</th><td><code>{shortId(def.published_by_user_id)}</code></td></tr>
                        <tr><th>发布时间</th><td>{fmtDate(def.published_at)}</td></tr>
                        <tr>
                          <th>审批链 / 证据</th>
                          <td>
                            <span className="badge badge-ok">{def.approvals.length} 票</span>
                            <span className="badge badge-muted" style={{ marginLeft: 4 }}>{def.evidence_refs.length} 证据</span>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                    {def.approvals.length > 0 && (
                      <>
                        <strong style={{ fontSize: 13 }}>审批记录：</strong>
                        <ul style={{ margin: "4px 0 8px 16px", padding: 0 }}>
                          {def.approvals.map((a, i) => (
                            <li key={`${a.role}-${a.decided_at}-${i}`}>
                              <code>{a.role}</code>　审批人 <code>{shortId(a.approver_user_id)}</code>
                              　决定：{a.decision}　时间：{fmtDate(a.decided_at)}
                            </li>
                          ))}
                        </ul>
                      </>
                    )}
                    {def.evidence_refs.length > 0 && (
                      <>
                        <strong style={{ fontSize: 13 }}>证据指针：</strong>
                        <ul
                          style={{ margin: "4px 0 12px 16px", padding: 0, maxHeight: 220, overflowY: "auto" }}
                        >
                          {def.evidence_refs.map((e) => (
                            <li key={e.id} style={{ wordBreak: "break-all", fontSize: 12 }}>
                              <code>{e.evidence_id}</code>
                              {e.target_entity_type ? (
                                <>　{e.target_entity_type} / {e.target_entity_id ?? "—"}</>
                              ) : null}
                              {e.project_id ? <>　项目 <code>{shortId(e.project_id)}</code></> : null}
                            </li>
                          ))}
                        </ul>
                      </>
                    )}
                  </>
                )}


                {/* 血缘数据：instance lineage */}
                {lineageData && (
                  <>
                <h4 style={{ margin: "12px 0 6px" }}>
                  实例血缘
                  <span className="hint" style={{ marginLeft: 8, fontWeight: "normal", fontSize: 12 }}>
                    （数据源 → 对象类型 → 字段映射）· 共 {lineageData.instance_lineage.length} 条绑定
                  </span>
                </h4>
                <table className="prop-table">
                  <thead>
                    <tr>
                      <th>对象类型</th>
                      <th>数据源</th>
                      <th>外部表</th>
                      <th>DS 类型</th>
                      <th>只读</th>
                      <th>质量摘要</th>
                      <th>字段映射</th>
                    </tr>
                  </thead>
                  <tbody>
                    {lineageData.instance_lineage.map((inst) => {
                      const rowKey = `inst-${b.id}-${inst.object_type_key}`
                      const expanded = expandedInstKey === rowKey
                      const propCount = Object.keys(inst.properties).length
                      return [
                        <tr key={rowKey}>
                          <td>{inst.object_type_key}</td>
                          <td><code>{inst.data_source_key ?? "—"}</code></td>
                          <td>{inst.external_table ?? "—"}</td>
                          <td>{inst.ds_kind ?? "—"}</td>
                          <td>{inst.read_only ? "✓" : "✗"}</td>
                          <td>
                            {inst.last_quality_summary != null
                              ? <span className="badge badge-ok">有检查记录</span>
                              : <span className="badge badge-muted">无</span>
                            }
                          </td>
                          <td>
                            {propCount > 0 && (
                              <button className="link-btn" onClick={() => setExpandedInstKey(expanded ? null : rowKey)}>
                                {propCount} 个字段 {expanded ? "▲" : "▼"}
                              </button>
                            )}
                          </td>
                        </tr>,
                        expanded && (
                          <tr key={`${rowKey}-props`}>
                            <td colSpan={7} style={{ background: "var(--surface-raised, #f9f9f9)", padding: "8px 12px" }}>
                              {inst.lineage_note && (
                                <p style={{ marginBottom: 8, fontSize: 12 }}><strong>血缘注记：</strong>{inst.lineage_note}</p>
                              )}
                              <table className="prop-table">
                                <thead>
                                  <tr>
                                    <th>属性键</th>
                                    <th>类型</th>
                                    <th>必填</th>
                                    <th>源字段</th>
                                    <th>转换</th>
                                    <th>脱敏策略</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {Object.entries(inst.properties).map(([key, p]) => (
                                    <tr key={key}>
                                      <td><code>{key}</code></td>
                                      <td>{p.data_type ?? "—"}</td>
                                      <td>{p.required ? "✓" : "—"}</td>
                                      <td><code>{p.source_field ?? "—"}</code></td>
                                      <td>{p.transform ?? "—"}</td>
                                      <td>{p.mask_strategy ?? "—"}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </td>
                          </tr>
                        ),
                      ]
                    })}
                  </tbody>
                </table>
                  </>
                )}
          </section>
        )
      })}
    </div>
  )
}
