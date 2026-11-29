"""Ecosystem OS M3 候选 5（C2 批次）：导师身份判定单一权威＋训练队列机械钉。

拍板落法（复用矩阵 §7-2，2026-11-29）：**零新角色枚举**——导师＝既有事实
推导（主分层 R3 ∨ 现行 R3 兼任行）∧ 已认证；队列两段只读零 DDL：
学员段＝现行 mentoring 培训权益行（平台陪跑队列），教学案例段＝本人
audit 席位授权的交付包十二字段白名单投影（「只见自己」由授权行天然保证）。

钉面：非导师 403 越权负例（无事实/admin 无隐式身份）／身份判定两向
（认证在↔不在、R3 承载在↔不在）／学员段闭集（mentoring 之外的
item_type、revoked、窗口过期均不进）／教学案例只见自己（他人授权不含、
非 audit 席位不含）／白名单键集 ≡ dispatch 真身／A4 只读快照／静态钉
（路由单点＋服务层零写入面＋零新角色枚举字面）。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.commercial.models import (
    CommercialEntitlement,
    CommercialRoleAssignment,
    TrainingEntitlement,
)
from fde_api.commercial.mentor_service import resolve_mentor
from fde_api.dispatch.access import grant_package_access, serialize_package_whitelist
from fde_api.dispatch.models import DeliveryPackage
from fde_api.solutions.models import ProjectSolution
from multi_tenant_harness import make_project, make_user

QUEUE_ROUTE = "/api/v1/commercial/mentor/queue"
_MENTOR_SERVICE_SRC = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "fde_api"
    / "commercial"
    / "mentor_service.py"
).read_text(encoding="utf-8")
_ROUTES_SRC = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "fde_api"
    / "commercial"
    / "routes.py"
).read_text(encoding="utf-8")

from test_ai_server_chat_mcp import access_headers  # noqa: E402


# ---------------------------------------------------------------- 造数助手


def _entitlement(db_session, user, *, commercial_role=None, certification="uncertified"):
    row = CommercialEntitlement(
        user_id=user.id,
        commercial_role=commercial_role,
        certification_status=certification,
    )
    db_session.add(row)
    db_session.commit()
    return row


def _assignment(db_session, user, *, role="R3", start=None, until=None):
    now = datetime.now(UTC)
    row = CommercialRoleAssignment(
        id=uuid4().hex,
        user_id=user.id,
        commercial_role=role,
        valid_from=start if start is not None else now - timedelta(days=1),
        valid_until=until,
        source_uri="fdeops://m3-c2/mentor-assignment.md",
        content_hash="a" * 64,
        assigned_by_user_id=user.id,  # 测试内自指即可（FK 只要求在场用户）
    )
    db_session.add(row)
    db_session.commit()
    return row


def _training(db_session, user, *, item_type="mentoring", status="active",
              granted_by=None, valid_until=None):
    row = TrainingEntitlement(
        id=uuid4().hex,
        user_id=user.id,
        item_type=item_type,
        status=status,
        valid_from=datetime.now(UTC) - timedelta(days=1),
        valid_until=valid_until,
        granted_by_user_id=(granted_by or user).id,
        note=None,
    )
    db_session.add(row)
    db_session.commit()
    return row


def _package(db_session, project, owner, *, round_no=1):
    """造一个交付包（dispatch 撮合域最小可投递实体——m3b harness 同款）。

    ``(project_id, dispatch_round)`` 唯一 ⇒ 同项目多包须错开轮次。
    """
    solution = ProjectSolution(
        project_id=project.id, name="教学案例方案", owner_user_id=owner.id
    )
    db_session.add(solution)
    db_session.flush()
    package = DeliveryPackage(
        id=solution.id,
        solution_id=solution.id,
        project_id=project.id,
        package_code=f"PKG-{uuid4().hex[:10].upper()}",
        dispatch_status="published",
        dispatch_round=round_no,
    )
    db_session.add(package)
    db_session.commit()
    return package


def _mentor(db_session, *, main_role="R3", certified=True) -> User:
    """标准导师：主分层 R3（或换兼任）＋已认证。"""
    user = make_user(db_session, "fde_engineer")
    _entitlement(db_session, user, commercial_role=main_role,
                 certification="certified" if certified else "uncertified")
    return user


# ---------------------------------------------------------------- 越权负例


def test_non_mentor_viewer_gets_403(db_session):
    """非导师负例：无任何事实的登录用户 ⇒ 403 mentor_required。"""
    viewer = make_user(db_session, "viewer")
    assert resolve_mentor(db_session, viewer) is None


def test_certified_but_no_carrier_gets_403(db_session):
    """身份两向（缺承载侧）：已认证但既无 R3 主分层也无兼任行 ⇒ 非导师。

    证伪「认证即导师」——(A ∨ B) 与 C 缺一不可。
    """
    user = make_user(db_session, "viewer")
    _entitlement(db_session, user, commercial_role="R1", certification="certified")
    assert resolve_mentor(db_session, user) is None


def test_carrier_but_uncertified_gets_403(db_session):
    """身份两向（缺资格侧）：R3 主分层但未认证 ⇒ 非导师（未认证不得带学员）。"""
    user = make_user(db_session, "fde_engineer")
    _entitlement(db_session, user, commercial_role="R3", certification="uncertified")
    assert resolve_mentor(db_session, user) is None


def test_expired_assignment_does_not_confer_identity(db_session):
    """兼任行过期 ⇒ 不构成身份（生效区间是兼任语义的组成部分）。"""
    now = datetime.now(UTC)
    user = make_user(db_session, "viewer")
    _entitlement(db_session, user, commercial_role="R2", certification="certified")
    _assignment(
        db_session, user,
        start=now - timedelta(days=10), until=now - timedelta(days=1),
    )
    assert resolve_mentor(db_session, user) is None


def test_route_403_for_viewer_and_admin(client, settings, db_session):
    """路由负例：viewer 与 admin 均 403 mentor_required（admin 无隐式导师身份）。"""
    viewer = make_user(db_session, "viewer")
    admin = make_user(db_session, "admin")
    assert viewer.role != "admin"
    for user in (viewer, admin):
        response = client.get(QUEUE_ROUTE, headers=access_headers(user, settings))
        assert response.status_code == 403, response.json
        assert response.json["error"]["code"] == "mentor_required"


def test_route_403_even_for_admin_with_full_mentor_facts(
    client, settings, db_session
):
    """admin 事实齐备（R3＋认证）仍 403——admin 治理面另有入口，队列不隐式放行
    （判定单一权威语义：身份推导不因 admin 角色短路）。"""
    admin = make_user(db_session, "admin")
    _entitlement(db_session, admin, commercial_role="R3", certification="certified")
    response = client.get(QUEUE_ROUTE, headers=access_headers(admin, settings))
    assert response.status_code == 403, response.json
    assert response.json["error"]["code"] == "mentor_required"


# ---------------------------------------------------------------- 身份正例


def test_main_role_r3_certified_is_mentor_via_main_role(db_session):
    """正例（A 侧）：主分层 R3＋已认证 ⇒ 导师，via=main_role。"""
    mentor = _mentor(db_session)
    identity = resolve_mentor(db_session, mentor)
    assert identity is not None
    assert identity["via"] == "main_role"
    assert identity["certified"] is True
    assert "assignment" not in identity


def test_assignment_confers_mentor_via_assignment(db_session):
    """正例（B 侧）：主分层 R2＋现行 R3 兼任行＋已认证 ⇒ via=assignment。"""
    user = make_user(db_session, "viewer")
    _entitlement(db_session, user, commercial_role="R2", certification="certified")
    row = _assignment(db_session, user)
    identity = resolve_mentor(db_session, user)
    assert identity is not None
    assert identity["via"] == "assignment"
    assert identity["assignment"]["id"] == row.id
    assert identity["assignment"]["source_uri"].startswith("fdeops://")


def test_route_200_shape_for_mentor(client, settings, db_session):
    """路由正例：导师 200；identity/trainees/teaching_cases 三段在场。"""
    mentor = _mentor(db_session)
    response = client.get(QUEUE_ROUTE, headers=access_headers(mentor, settings))
    assert response.status_code == 200, response.json
    data = response.json["data"]
    assert data["identity"]["via"] == "main_role"
    assert data["trainees"] == []
    assert data["teaching_cases"] == []


# ---------------------------------------------------------------- 学员段闭集


def test_trainee_segment_closes_on_live_mentoring_rows(client, settings, db_session):
    """学员段闭集：只收现行 mentoring 行；training/certification、revoked、
    窗口过期的行一律不进（mentoring 是培训项类型，不是队列入口的泛化）。"""
    mentor = _mentor(db_session)
    trainee = make_user(db_session, "viewer")
    keep = _training(db_session, trainee)  # 现行 mentoring：唯一应入队的行
    _training(db_session, trainee, item_type="training")  # 他类型不进
    _training(db_session, trainee, item_type="certification")  # 他类型不进
    _training(db_session, trainee, status="revoked")  # 撤销不进
    _training(  # 窗口已过不进
        db_session, trainee,
        valid_until=datetime.now(UTC) - timedelta(days=1),
    )

    response = client.get(QUEUE_ROUTE, headers=access_headers(mentor, settings))
    assert response.status_code == 200
    trainees = response.json["data"]["trainees"]
    assert [row["id"] for row in trainees] == [keep.id]
    entry = trainees[0]
    assert entry["user_id"] == trainee.id
    assert entry["expired"] is False
    # 白名单纪律：学员段键集显式闭集（新增 ORM 字段不自动进响应）
    assert set(entry) == {
        "id", "user_id", "trainee_display_name", "purchased_at",
        "valid_from", "valid_until", "expired", "note",
    }


# ---------------------------------------------------------------- 教学案例段


def test_teaching_cases_only_own_audit_grants(client, settings, db_session):
    """教学案例只见自己：M1 的 audit 授权包进 M1 队列；M2（无授权）不含；
    非 audit 席位（delivery）授权不进教学案例段。"""
    owner = make_user(db_session, "project_lead")
    project = make_project(db_session, owner, code=f"M3C2{uuid4().hex[:6]}")
    package_own = _package(db_session, project, owner, round_no=1)
    package_other = _package(db_session, project, owner, round_no=2)
    mentor_a = _mentor(db_session)
    mentor_b = _mentor(db_session)

    grant_package_access(
        db_session, package_id=package_own.id, user_id=mentor_a.id,
        role="audit", granted_by_user_id=owner.id,
    )
    grant_package_access(
        db_session, package_id=package_other.id, user_id=mentor_a.id,
        role="delivery", granted_by_user_id=owner.id,  # 非 audit 席位
    )
    db_session.commit()

    queue_a = client.get(QUEUE_ROUTE, headers=access_headers(mentor_a, settings))
    assert queue_a.status_code == 200
    cases_a = queue_a.json["data"]["teaching_cases"]
    assert [row["id"] for row in cases_a] == [package_own.id], (
        "教学案例段须只含本人 audit 席位授权的包（delivery 授权不进）"
    )

    queue_b = client.get(QUEUE_ROUTE, headers=access_headers(mentor_b, settings))
    assert queue_b.status_code == 200
    assert queue_b.json["data"]["teaching_cases"] == [], (
        "无授权导师的教学案例段必须为空（只见自己）"
    )


def test_teaching_case_keys_equal_dispatch_whitelist(
    client, settings, db_session
):
    """白名单纪律②：教学案例段键集 ≡ dispatch 十二字段白名单真身键集
    （防直出 ORM/旁路白名单）。"""
    owner = make_user(db_session, "project_lead")
    project = make_project(db_session, owner, code=f"M3C2{uuid4().hex[:6]}")
    package = _package(db_session, project, owner)
    mentor = _mentor(db_session)
    grant_package_access(
        db_session, package_id=package.id, user_id=mentor.id,
        role="audit", granted_by_user_id=owner.id,
    )
    db_session.commit()

    response = client.get(QUEUE_ROUTE, headers=access_headers(mentor, settings))
    assert response.status_code == 200
    case = response.json["data"]["teaching_cases"][0]
    assert set(case) == set(serialize_package_whitelist(
        package,
        solution=db_session.get(ProjectSolution, package.solution_id),
        project=project,
        workbench_manifest={},
    ))


# ---------------------------------------------------------------- 只读纪律


def test_queue_read_is_side_effect_free(client, settings, db_session):
    """A4 只读纪律：队列调用前后 OperationEvent 计数不变（零写入面）。"""
    from fde_api.workbench.models import OperationEvent

    mentor = _mentor(db_session)
    trainee = make_user(db_session, "viewer")
    _training(db_session, trainee)
    before = len(db_session.query(OperationEvent).all())
    response = client.get(QUEUE_ROUTE, headers=access_headers(mentor, settings))
    assert response.status_code == 200
    after = len(db_session.query(OperationEvent).all())
    assert after == before, "队列读面不得落任何事件"


# ---------------------------------------------------------------- 静态钉


def test_route_literal_is_single_point():
    """路由单点钉：``/mentor/queue`` 字面量在 routes.py 恰一处（多挂即漂移）。"""
    assert _ROUTES_SRC.count('"/mentor/queue"') == 1


def test_mentor_service_has_no_write_face():
    """零写入面钉：服务层无 add/commit/flush/revoke 调用（纯读投影）。"""
    for token in (".add(", ".commit(", ".flush(", "revoke_package_access"):
        assert token not in _MENTOR_SERVICE_SRC, f"服务层出现写入面 {token}"


def test_mentor_service_introduces_no_new_role_enum():
    """零新角色枚举钉：判定字面量只允许既有闭集值（R3/certified/mentoring/
    audit）；出现第五种角色字面量即红。"""
    allowed_role_literals = {'"R3"'}
    for literal in ('"R1"', '"R2"', '"R4"', "'R1'", "'R2'", "'R4'",
                    '"mentor"', "'mentor'", '"L5"', "'L5'"):
        assert literal not in _MENTOR_SERVICE_SRC, (
            f"服务层出现新角色字面量 {literal}（零新枚举红线）"
        )
    assert allowed_role_literals  # R3 是唯一承载档（结构性自证非空）
