"""导师身份判定单一权威＋训练队列只读投影（Ecosystem M3 候选 5，2026-11-29）。

落法（复用矩阵 §7-2 拍板）：**零新角色枚举**——「导师」不是枚举值，是既有
事实的单一权威推导（本模块是唯一判定入口，消费方不得自带判定）：

- 事实 A（主分层）：``commercial_entitlements.commercial_role == "R3"``；
- 事实 B（兼任）：``commercial_role_assignments`` 存在现行区间覆盖当下的
  R3 行（生效区间＋书面依据由兼任机制自带——T4 载体）；
- 事实 C（资格闸）：``certification_status == "certified"``（未认证不得带
  学员——试点缺省口径，留痕可推翻）。

**导师 = (A ∨ B) ∧ C**。admin 无隐式导师身份（队列是导师工作台读面，
admin 治理面另有入口）。

队列两段（全部只读、零 DDL、零新表、零新路由域——挂 commercial 蓝图）：

- **学员段**＝``training_entitlements`` 中 ``item_type="mentoring"`` 且
  现行（status=active ∧ 窗口未过）的行——**平台陪跑队列**语义：学员↔导师
  归属载体本期不落（零 DDL），试点期全导师共享平台队列；诚实登记，可推翻。
- **教学案例段**＝本人在 ``package_access`` 的 **audit 席位**未撤销授权对应
  的交付包，按 ``dispatch.access.serialize_package_whitelist`` 十二字段
  白名单投影（§9.2 纪律②：显式 schema 直出，禁止直出 ORM 对象）。导师
  默认无任何包授权，「教学案例只见自己」由授权行天然保证。

读面与 ``routes.py`` 同边界：不进 api_catalog（人工工作台面，AI 不可调用）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from fde_api.auth.models import User
from fde_api.commercial.models import (
    TRAINING_ITEM_TYPES,
    CommercialEntitlement,
    CommercialRoleAssignment,
    TrainingEntitlement,
)
from fde_api.commercial.service import CommercialServiceError

# 导师承载档＝R3（交付者）：主分层或兼任行任一即可（矩阵 §7-2；零新枚举）
MENTOR_CARRIER_ROLE = "R3"
_MENTOR_CERTIFICATION = "certified"
_MENTOR_TRAINING_ITEM = "mentoring"

# 闭集防漂移：队列查询字面量必须仍在培训项闭集内（枚举改名当场炸、不静默失配）
assert _MENTOR_TRAINING_ITEM in TRAINING_ITEM_TYPES


def _error(code: str, message: str, status: int = 400) -> CommercialServiceError:
    return CommercialServiceError(code, message, status)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _assignment_live(row: CommercialRoleAssignment, now: datetime) -> bool:
    """现行区间判定：``valid_from <= now`` 且（``valid_until`` 空 ∨ ``> now``）。"""
    if row.valid_from > now:
        return False
    return row.valid_until is None or row.valid_until > now


def resolve_mentor(session: Session, user: User) -> dict[str, Any] | None:
    """导师身份判定（唯一权威）。非导师返回 ``None``。

    返回体（导师时）：``via``（main_role/assignment）＋承载兼任行最小投影
    （兼任承载时）＋``certified``。纯读零写（无 add/flush/commit）。
    """
    now = _now()
    entitlement = session.get(CommercialEntitlement, user.id)
    certified = bool(
        entitlement is not None
        and entitlement.certification_status == _MENTOR_CERTIFICATION
    )
    if not certified:
        return None  # 事实 C 资格闸：未认证不得带学员
    main_is_carrier = bool(
        entitlement is not None and entitlement.commercial_role == MENTOR_CARRIER_ROLE
    )
    # 现行兼任行取最新的（valid_from 降序首个现行行）；过期/未来行不构成身份
    live_assignment = None
    for row in session.scalars(
        select(CommercialRoleAssignment)
        .where(
            CommercialRoleAssignment.user_id == user.id,
            CommercialRoleAssignment.commercial_role == MENTOR_CARRIER_ROLE,
        )
        .order_by(CommercialRoleAssignment.valid_from.desc())
    ).all():
        if _assignment_live(row, now):
            live_assignment = row
            break
    if not main_is_carrier and live_assignment is None:
        return None  # 事实 A/B 双缺：无 R3 承载
    identity: dict[str, Any] = {
        "via": "main_role" if main_is_carrier else "assignment",
        "certified": True,
    }
    if live_assignment is not None:
        identity["assignment"] = {
            "id": live_assignment.id,
            "commercial_role": live_assignment.commercial_role,
            "valid_from": live_assignment.valid_from.isoformat(),
            "valid_until": (
                live_assignment.valid_until.isoformat()
                if live_assignment.valid_until
                else None
            ),
            "source_uri": live_assignment.source_uri,
        }
    return identity


def _serialize_trainee_row(row: TrainingEntitlement, display_name: str) -> dict[str, Any]:
    """学员段白名单投影（显式 schema 直出——纪律同 dispatch §9.2②）。"""
    now = _now()
    return {
        "id": row.id,
        "user_id": row.user_id,
        "trainee_display_name": display_name,
        "purchased_at": row.purchased_at.isoformat() if row.purchased_at else None,
        "valid_from": row.valid_from.isoformat() if row.valid_from else None,
        "valid_until": row.valid_until.isoformat() if row.valid_until else None,
        "expired": bool(row.valid_until is not None and row.valid_until <= now),
        "note": row.note,
    }


def mentor_queue(session: Session, *, user: User) -> dict[str, Any]:
    """导师训练队列（只读）。非导师 403 ``mentor_required``（登录后工作台面
    的身份否定是明确语义，与公网免注册写面「404 不确认面存在」纪律分域）。"""
    if user.role == "admin":
        # admin 治理面另有入口；队列拒绝隐式放行（负例明确、判定单一）
        raise _error("mentor_required", "导师队列仅对导师身份开放。", 403)
    identity = resolve_mentor(session, user)
    if identity is None:
        raise _error("mentor_required", "导师队列仅对导师身份开放。", 403)

    now = _now()
    trainees = []
    for row in session.scalars(
        select(TrainingEntitlement)
        .where(
            TrainingEntitlement.item_type == _MENTOR_TRAINING_ITEM,
            TrainingEntitlement.status == "active",
        )
        .order_by(TrainingEntitlement.purchased_at.desc(), TrainingEntitlement.id)
    ).all():
        # 现行窗口：valid_until 空（长期）或未过；已过窗口的行不入队列
        if row.valid_until is not None and row.valid_until <= now:
            continue
        trainee = session.get(User, row.user_id)
        trainees.append(
            _serialize_trainee_row(row, trainee.display_name if trainee else "")
        )

    # 教学案例段：本人 audit 席位授权的交付包（延迟导入：dispatch ⇄ projects
    # 包环先例同款——channel_guard.py / access.py 的懒导入纪律）
    from fde_api.dispatch.access import (  # noqa: PLC0415
        has_package_access,
        list_accessible_package_ids,
        serialize_package_whitelist,
    )
    from fde_api.dispatch.models import DeliveryPackage  # noqa: PLC0415
    from fde_api.dispatch.packages import _workbench_manifest  # noqa: PLC0415
    from fde_api.solutions.models import ProjectSolution  # noqa: PLC0415
    from fde_api.workbench.models import Project  # noqa: PLC0415

    teaching_cases: list[dict[str, Any]] = []
    for package_id in list_accessible_package_ids(session, user=user):
        if not has_package_access(
            session, user=user, package_id=package_id, roles=("audit",)
        ):
            continue
        package = session.get(DeliveryPackage, package_id)
        if package is None:
            continue
        solution = session.get(ProjectSolution, package.solution_id)
        project = session.get(Project, package.project_id)
        if solution is None or project is None:
            continue  # 悬挂指针（FK 完整性外）不投影，跳过而非带 None 下探
        teaching_cases.append(
            serialize_package_whitelist(
                package,
                solution=solution,
                project=project,
                workbench_manifest=_workbench_manifest(session, package),
            )
        )
    return {
        "identity": identity,
        "trainees": trainees,
        "teaching_cases": teaching_cases,
    }
