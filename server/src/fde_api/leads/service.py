"""线索受理层服务：表单导入（P1）／去重合并／掩码／状态机（漏斗-3）。

纪律（决策记录重建版 §1）：

- **USCC 去重只做受理层标记**——同 USCC 重复提交不新开行，原行
  ``submit_count`` 递增（部分唯一索引兜底并发）；**额度闸不在此复制**。
- **载荷白名单投影**——``payload_json`` 只落允许名单内的键，来源多余键
  （含来源 IP 一类采集面）不落库；无 USCC 的线索不去重（每条一行，
  联系方式去重本期不做，OWNER 2026-12-10 拍板）。
- **USCC 对外呈现一律掩码**（``9111****XY`` 口径）：库内存规范化明文
  （去重必需），序列化面只出 ``uscc_masked``，明文不出服务端。
- **状态机**：``new → pooled → converted / rejected``；converted/rejected
  终态不可再流转（机械钉在测试）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from fde_api.leads.models import (
    LEAD_INTAKE_CONVERTED_TYPES,
    LEAD_INTAKE_SOURCES,
    LEAD_INTAKE_STATUSES,
    LeadIntake,
)


class LeadIntakeServiceError(Exception):
    """服务层错误（code 供路由/CLI 转 error_response/ClickException）。"""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass(frozen=True)
class LeadLineError:
    """JSONL 批导入的行级错误（不阻断整批：合法行照常受理）。"""

    line: int
    code: str
    message: str


#: USCC 掩码口径（OWNER 拍板 2026-12-10）：前 4 + ``****`` + 后 2。
USCC_MASKED_MIDDLE = "****"

#: contact_form 载荷白名单投影（键 → 长度上限；映射外的键不落库）。
CONTACT_FORM_PAYLOAD_ALLOWLIST: dict[str, int] = {
    "contact": 200,
    "name": 100,
    "region": 50,
    "consent": 0,  # 布尔位不设长度
    "submitted_at": 40,
    "message": 1000,
}

#: contact 渠道列上限（与白名单 contact 键同宽）。
_CONTACT_CHANNEL_MAX = CONTACT_FORM_PAYLOAD_ALLOWLIST["contact"]

#: 状态机合法流转闭集（converted/rejected 终态：不出边）。
_ALLOWED_STATUS_TRANSITIONS = {
    ("new", "pooled"),
    ("new", "rejected"),
    ("pooled", "converted"),
    ("pooled", "rejected"),
}


def mask_uscc(uscc: str | None) -> str | None:
    """USCC 掩码（仅用于一切对外呈现；明文不出服务端）。"""
    if not uscc:
        return None
    if len(uscc) < 6:
        return USCC_MASKED_MIDDLE
    return f"{uscc[:4]}{USCC_MASKED_MIDDLE}{uscc[-2:]}"


def _text_field(raw: dict[str, Any], key: str) -> str | None:
    """可空字符串字段：缺席/None ⇒ None；非字符串或超长 ⇒ None（调用方判）。"""
    value = raw.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    return value


def validate_contact_form_line(raw: object) -> tuple[dict[str, Any] | None, LeadLineError | None]:
    """校验一行表单导出并产出受理投影。

    返回 ``(parsed | None, error | None)``：合法行返回投影 dict（含规范化
    uscc 与白名单 payload），非法行返回行级错误。
    """
    if not isinstance(raw, dict):
        return None, LeadLineError(0, "invalid_line", "每行必须是一个 JSON 对象。")
    contact = raw.get("contact")
    if not isinstance(contact, str) or not contact.strip():
        return None, LeadLineError(0, "invalid_contact", "contact 必填且是非空字符串。")
    if len(contact.strip()) > _CONTACT_CHANNEL_MAX:
        return None, LeadLineError(0, "invalid_contact", f"contact 长度须 ≤{_CONTACT_CHANNEL_MAX}。")
    if raw.get("consent") is not True:
        return None, LeadLineError(0, "consent_required", "consent 必须为 true（表单同意位硬闸）。")

    uscc_raw = raw.get("uscc")
    uscc: str | None = None
    if uscc_raw is not None and uscc_raw != "":
        # 懒导入防包环（leads → commercial 单向；沿用仓库跨域懒导入惯例）。
        # 复用商业域同一校验器＝「一主体一份额度」的 subject_key 同规。
        from fde_api.commercial.quota_service import CommercialServiceError, normalize_subject_key

        try:
            uscc = normalize_subject_key(uscc_raw)
        except CommercialServiceError as error:
            return None, LeadLineError(0, "invalid_uscc", error.message)

    payload: dict[str, Any] = {}
    for key, max_len in CONTACT_FORM_PAYLOAD_ALLOWLIST.items():
        if key not in raw or raw[key] is None:
            continue
        value = raw[key]
        if key == "consent":
            payload[key] = bool(value)
            continue
        if not isinstance(value, str):
            return None, LeadLineError(0, "invalid_request", f"{key} 必须是字符串。")
        if len(value) > max_len:
            return None, LeadLineError(0, "invalid_request", f"{key} 长度须 ≤{max_len}。")
        payload[key] = value
    return {
        "uscc": uscc,
        "contact_channel": contact.strip(),
        "contact_name": _text_field(raw, "name"),
        "payload": payload,
    }, None


def import_contact_form_entries(
    session: Session,
    entries: list[object],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """批量受理 contact_form 线索（P1 运营手动导入 CLI 的服务真身）。

    行级错误不阻断整批：合法行照常落库；同 USCC（含同批内重复）合并到
    首行计数。调用方负责事务（CLI 用 ``session.begin()`` 整批原子）。
    """
    submitted_at = now or datetime.now(UTC)
    errors: list[LeadLineError] = []
    parsed: list[dict[str, Any]] = []
    for line_no, raw in enumerate(entries, start=1):
        row_parsed, error = validate_contact_form_line(raw)
        if error is not None:
            errors.append(LeadLineError(line_no, error.code, error.message))
            continue
        assert row_parsed is not None
        parsed.append(row_parsed)

    imported = 0
    deduped = 0
    for item in parsed:
        uscc = item["uscc"]
        existing: LeadIntake | None = None
        if uscc:
            existing = session.scalars(
                select(LeadIntake).where(LeadIntake.uscc == uscc).limit(1)
            ).first()
        if existing is not None:
            # 受理层去重标记：不新开行，原行计数递增（额度闸不在受理层复制）；
            # 联系面以最新提交为准（运营要的是最新触点）。
            existing.submit_count += 1
            existing.last_submitted_at = submitted_at
            existing.payload_json = item["payload"]
            existing.contact_channel = item["contact_channel"]
            if item["contact_name"]:
                existing.contact_name = item["contact_name"]
            deduped += 1
        else:
            session.add(
                LeadIntake(
                    source="contact_form",
                    status="new",
                    uscc=uscc,
                    contact_name=item["contact_name"],
                    contact_channel=item["contact_channel"],
                    payload_json=item["payload"],
                    submit_count=1,
                    last_submitted_at=submitted_at,
                )
            )
            imported += 1
        session.flush()
    return {
        "received": len(entries),
        "imported": imported,
        "deduped": deduped,
        "errors": [
            {"line": error.line, "code": error.code, "message": error.message}
            for error in errors
        ],
    }


def set_intake_status(
    session: Session,
    intake_id: str,
    new_status: str,
    *,
    converted_type: str | None = None,
    converted_id: str | None = None,
    ops_note: str | None = None,
) -> LeadIntake:
    """运营状态流转（CLI；状态机闭集见 ``_ALLOWED_STATUS_TRANSITIONS``）。"""
    if new_status not in LEAD_INTAKE_STATUSES:
        raise LeadIntakeServiceError(
            "invalid_status",
            "status 只接受 " + "/".join(LEAD_INTAKE_STATUSES) + "。",
        )
    row = session.get(LeadIntake, intake_id)
    if row is None:
        raise LeadIntakeServiceError("intake_not_found", "线索受理行不存在。", 404)
    if (row.status, new_status) not in _ALLOWED_STATUS_TRANSITIONS:
        raise LeadIntakeServiceError(
            "invalid_status_transition",
            f"状态不允许从 {row.status} 流转到 {new_status}（converted/rejected 为终态）。",
            409,
        )
    if new_status == "converted":
        if converted_type not in LEAD_INTAKE_CONVERTED_TYPES:
            raise LeadIntakeServiceError(
                "invalid_request",
                "converted 必须携带 converted_type（project/opportunity）。",
            )
        if not converted_id:
            raise LeadIntakeServiceError("invalid_request", "converted 必须携带 converted_id。")
        row.converted_type = converted_type
        row.converted_id = converted_id
    row.status = new_status
    if ops_note:
        row.ops_note = ops_note
    session.flush()
    return row


def list_intakes(
    session: Session,
    *,
    source: str | None = None,
    status: str | None = None,
    limit: int = 100,
) -> list[LeadIntake]:
    """运营只读列表（created_at 倒序；过滤参数闭集校验在路由层）。"""
    stmt = select(LeadIntake).order_by(LeadIntake.created_at.desc(), LeadIntake.id).limit(limit)
    if source is not None:
        stmt = stmt.where(LeadIntake.source == source)
    if status is not None:
        stmt = stmt.where(LeadIntake.status == status)
    return list(session.scalars(stmt))


def serialize_intake(row: LeadIntake) -> dict[str, Any]:
    """运营呈现投影——USCC 只出掩码键，明文键不存在于此 dict。"""
    return {
        "id": row.id,
        "source": row.source,
        "status": row.status,
        "subject_key": row.subject_key,
        "uscc_masked": mask_uscc(row.uscc),
        "contact_name": row.contact_name,
        "contact_channel": row.contact_channel,
        "submit_count": row.submit_count,
        "last_submitted_at": row.last_submitted_at.isoformat() if row.last_submitted_at else None,
        "payload": row.payload_json or {},
        "ops_note": row.ops_note,
        "converted_type": row.converted_type,
        "converted_id": row.converted_id,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def assert_source_in_closure(source: str) -> None:
    """来源闭集守卫（P2/P3 接线前防笔误；越集即抛）。"""
    if source not in LEAD_INTAKE_SOURCES:
        raise LeadIntakeServiceError(
            "invalid_source", "source 只接受 " + "/".join(LEAD_INTAKE_SOURCES) + "。"
        )


def record_registration_lead(
    session: Session,
    *,
    user_id: str,
    email: str | None,
    display_name: str | None,
    subject_key: str | None,
) -> LeadIntake:
    """P2：注册事务内同事务写 lead_intakes(source='registration')。

    调用方持有外层事务（``register_account`` 的调用者负责 ``session.begin()``）；
    本函数不自开事务，直接在外层事务内写库——注册失败则线索也不落（原子）。

    USCC 去重语义与 P1 一致：同 USCC 在任一已有行（无论 source）→ 合并（计数
    递增＋补写 registration_user_id）；无 USCC 或未命中 → 新建
    ``source='registration'`` 行。企业入口的 ``subject_key`` 即规范化 USCC；
    个人入口（founder/deliverer/partner）无 subject_key，不去重。
    """
    now = datetime.now(UTC)
    uscc = subject_key  # 企业入口的 subject_key 已经过 normalize_subject_key
    existing: LeadIntake | None = None
    if uscc:
        # 全局唯一索引跨 source——先查防 IntegrityError（同 P1 import_contact_form 口径）
        existing = session.scalars(
            select(LeadIntake).where(LeadIntake.uscc == uscc).limit(1)
        ).first()
    if existing is not None:
        # 合并：计数递增 + 补写联系面（取最新）
        existing.submit_count += 1
        existing.last_submitted_at = now
        if display_name:
            existing.contact_name = display_name
        if email:
            existing.contact_channel = email
        # 补写 registration_user_id（首次注册时补填；二次注册重合并不覆盖）
        if existing.registration_user_id is None:
            existing.registration_user_id = user_id
        session.flush()
        return existing
    intake = LeadIntake(
        source="registration",
        status="new",
        uscc=uscc,
        contact_name=display_name,
        contact_channel=email,
        registration_user_id=user_id,
        submit_count=1,
        last_submitted_at=now,
    )
    session.add(intake)
    session.flush()
    return intake


def record_diag_claim_lead(
    session: Session,
    *,
    diag_claim_id: str,
    contact_name: str | None,
    contact_channel: str | None,
    subject_key: str | None,
    uscc: str | None = None,
) -> LeadIntake:
    """P3：诊断认领生效时同事务写 lead_intakes(source='diag_claim')。

    调用方（``diagnostics.claim_service.accept_claim``）持有外层事务；本函数
    不自开事务——认领裁定失败则线索也不落（原子）。

    ``diag_claim_id`` 挂诊断认领单指针（P3 预置列）；``subject_key`` 为认领方
    声明的主体标识（规范化 USCC 时走跨来源去重合并，同 P1/P2 口径；无 USCC
    的个人认领不去重，每条一行）。诊断会话的留资联系方式明文**不进受理层**
    （红线：claim_service 台账行纪律）——``contact_channel`` 只落认领方声明
    的代表联系方式。
    """
    now = datetime.now(UTC)
    merged: LeadIntake | None = None
    if uscc:
        merged = session.scalars(
            select(LeadIntake).where(LeadIntake.uscc == uscc).limit(1)
        ).first()
    if merged is not None:
        merged.submit_count += 1
        merged.last_submitted_at = now
        if diag_claim_id and merged.diag_claim_id is None:
            merged.diag_claim_id = diag_claim_id
        if contact_name:
            merged.contact_name = contact_name
        if contact_channel:
            merged.contact_channel = contact_channel
        session.flush()
        return merged
    intake = LeadIntake(
        source="diag_claim",
        status="pooled",
        uscc=uscc,
        contact_name=contact_name,
        contact_channel=contact_channel,
        diag_claim_id=diag_claim_id,
        submit_count=1,
        last_submitted_at=now,
    )
    session.add(intake)
    session.flush()
    return intake


def convert_lead_to_project(
    session: Session,
    *,
    intake_id: str,
    project_id: str,
) -> LeadIntake:
    """P3：立项转化回写——converted_type='project' + converted_id + 状态推 converted。

    调用方（``projects.service.create_project``）持有外层事务；立项失败则
    回写也不落（原子）。仅接受非终态行：已 converted/rejected 的线索拒绝
    二次转化（状态机不出边，同 ``set_intake_status`` 纪律）。
    """
    intake = session.get(LeadIntake, intake_id, with_for_update=True)
    if intake is None:
        raise LeadIntakeServiceError("intake_not_found", "线索不存在。", 404)
    if intake.status in ("converted", "rejected"):
        raise LeadIntakeServiceError(
            "intake_terminal", "该线索已到终态，不可再转化。", 409
        )
    intake.status = "converted"
    intake.converted_type = "project"
    intake.converted_id = project_id
    session.flush()
    return intake
