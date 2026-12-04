import { describe, expect, it } from "vitest"

import { normalizeLineage } from "./OntologyBindingPanel"

/**
 * 血缘响应形状契约钉。
 *
 * 真契约（ontology-service `routers/grounding_lineage.py` 的 `out`）：
 *   - `definition_lineage`＝**版本级单对象**（变更集/创建人/发布人/审批链/证据指针）；
 *   - `instance_lineage`＝数组（数据源 → 对象类型 → 字段映射）。
 *
 * 本面板初版把 `definition_lineage` 误声明成数组（按注释想当然），渲染期直接崩
 * ——本组用例把真契约逐字段钉住，防止再次漂移；并锁住「形状不符 → 显式降级、
 * 不白屏」的归一行为。
 */

const REAL_LINEAGE = {
  ontology_id: "ont-1",
  ontology_version_id: "ver-1",
  version: "v3",
  definition_lineage: {
    ontology_id: "ont-1",
    version: "v3",
    snapshot_sha256: "a".repeat(64),
    source_change_set_id: "cs-9",
    created_by_user_id: "user-1",
    captured_from: "af1-candidates",
    published_by_user_id: "user-2",
    published_at: "2026-11-20 10:00:00",
    approvals: [
      { role: "business_owner", approver_user_id: "user-3", decision: "approve", decided_at: "2026-11-19 09:00:00" },
    ],
    evidence_refs: [
      {
        id: "ev-1",
        project_id: "proj-1",
        evidence_id: "evidence-1",
        target_entity_type: "property_definitions",
        target_entity_id: "equipment_serial_no",
      },
    ],
  },
  instance_lineage: [
    {
      object_type_key: "equipment",
      binding_key: "ob-1",
      data_source_key: "ds-1",
      ds_kind: "csv",
      credential_handle_scheme: "https://",
      read_only: true,
      external_table: "main.equipment",
      external_pk: "serial_no",
      filter_expr: null,
      lineage_note: "每日全量",
      properties: {
        serial_no: {
          data_type: "string",
          required: true,
          source_field: "serial_no",
          transform: "identity",
          mask_strategy: "none",
          source_location: "main.equipment.serial_no",
        },
      },
      last_quality_summary: { rows: 10 },
    },
  ],
}

describe("normalizeLineage", () => {
  it("normalizes the real backend shape (definition_lineage is an object)", () => {
    const out = normalizeLineage(REAL_LINEAGE)
    expect(out).not.toBeNull()
    expect(out!.definition_lineage.source_change_set_id).toBe("cs-9")
    expect(out!.definition_lineage.approvals).toHaveLength(1)
    expect(out!.definition_lineage.approvals[0].role).toBe("business_owner")
    expect(out!.definition_lineage.evidence_refs[0].evidence_id).toBe("evidence-1")
    expect(out!.instance_lineage).toHaveLength(1)
    expect(out!.instance_lineage[0].object_type_key).toBe("equipment")
    expect(out!.instance_lineage[0].properties.serial_no.source_field).toBe("serial_no")
  })

  it("survives the legacy array shape of definition_lineage without crashing", () => {
    const out = normalizeLineage({
      ...REAL_LINEAGE,
      definition_lineage: [REAL_LINEAGE.definition_lineage],
    })
    expect(out).not.toBeNull()
    expect(out!.definition_lineage.version).toBe("v3")
  })

  it("degrades to empty structures when fields are missing or malformed", () => {
    const out = normalizeLineage({ definition_lineage: "not-an-object", instance_lineage: 42 })
    expect(out).not.toBeNull()
    expect(out!.definition_lineage.approvals).toEqual([])
    expect(out!.definition_lineage.evidence_refs).toEqual([])
    expect(out!.instance_lineage).toEqual([])
  })

  it("returns null for a non-object payload", () => {
    expect(normalizeLineage(null)).toBeNull()
    expect(normalizeLineage("boom")).toBeNull()
    expect(normalizeLineage([1, 2, 3])).toBeNull()
  })
})
