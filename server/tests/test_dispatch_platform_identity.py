"""审计 P0-1（2026-12-03）：派单域「平台侧」判定＝角色 ∧ 平台身份（fail-closed）。

漏洞链（定向业务审计现役 P0-1，2026-12-03）：``project_lead`` 是**企业注册
初始角色**（registration/service.py INITIAL_ROLES），单租户时代「角色名＝
平台侧」的判定让任意企业注册账号可行使撤回／接单（把自己加成成员并占交付
席位）／指派／撮合／看全平台档案与争议单等平台动作。本文件钉住：

- **企业身份**（org_id 非空 ∧ is_platform_user=False ∧ 非 admin）——平台侧
  动作一律 403；
- **存量平台身份**（org_id IS NULL ∧ is_platform_user=true）与 admin——语义
  零变化（M1「存量不回填」红线）；
- 判定单一权威 = ``dispatch/access.py::is_dispatch_platform_operator``。
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.auth.tokens import issue_access_token
from fde_api.dispatch.models import DeliveryPackage
from fde_api.orgs.isolation import is_platform_identity
from fde_api.orgs.models import Org, new_org_id
from fde_api.solutions.models import ProjectSolution
from fde_api.workbench.models import IndustryTemplate, IndustryTemplateVersion, Project

from conftest import INITIAL_PASSWORD

_INITIAL_PASSWORD = INITIAL_PASSWORD


# ---------------------------------------------------------------------------
# 夹具（模型层直插——沿 test_dispatch_p0._dispatch_context 先例）
# ---------------------------------------------------------------------------


def _enterprise_org(db_session) -> Org:
    org = Org(id=new_org_id(), name=f"企业-{uuid4().hex[:8]}", org_type="enterprise")
    db_session.add(org)
    # client 请求走独立 session：夹具先落库可见（沿 test_dispatch_p1_r6 先例）
    db_session.commit()
    return org


def _user(db_session, *, role: str, org: Org | None, is_platform_user: bool) -> User:
    user = User(
        username=f"{role}.{uuid4().hex[:8]}",
        display_name=f"用户-{uuid4().hex[:4]}",
        role=role,
        password_hash=hash_password(_INITIAL_PASSWORD),
        must_change_password=False,
        is_active=True,
        org_id=org.id if org is not None else None,
        is_platform_user=is_platform_user,
    )
    db_session.add(user)
    db_session.commit()
    return user


def _enterprise_project_lead(db_session) -> User:
    return _user(
        db_session, role="project_lead", org=_enterprise_org(db_session), is_platform_user=False
    )


def _legacy_platform_project_lead(db_session) -> User:
    """存量形态：org_id IS NULL 且迁移回填 is_platform_user=true（语义零变化面）。"""
    return _user(db_session, role="project_lead", org=None, is_platform_user=True)


def _admin(db_session) -> User:
    return _user(db_session, role="admin", org=None, is_platform_user=True)


def _auth_headers(settings, user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_access_token(user, settings)}"}


def _published_package(db_session, *, status: str = "published") -> DeliveryPackage:
    platform_actor = _admin(db_session)
    template = IndustryTemplate(
        template_key=f"pit-tpl-{uuid4().hex[:8]}",
        name="平台身份模板",
        industry_name="制造业",
    )
    version = IndustryTemplateVersion(
        template=template,
        name="平台身份模板 v1",
        industry_name="制造业",
        version_number=1,
        status="published",
    )
    project = Project(
        project_code=f"PIT-{uuid4().hex[:6].upper()}",
        name="平台身份判定项目",
        enterprise_code=f"星河平台身份·制造·{uuid4().hex[:6]}",
        planned_start_date=datetime.now(UTC).date(),
        leader_user_id=platform_actor.id,
        source_template_version=version,
        template_snapshot={"industry_name": "制造业", "modules": []},
    )
    db_session.add_all([platform_actor, project])
    db_session.flush()
    solution = ProjectSolution(
        project_id=project.id,
        name="平台身份方案",
        owner_user_id=platform_actor.id,
    )
    db_session.add(solution)
    db_session.flush()
    package = DeliveryPackage(
        id=solution.id,  # §2.2：package_id 直接引用 ProjectSolution.id
        solution_id=solution.id,
        project_id=project.id,
        package_code=f"PKG-{uuid4().hex[:10].upper()}",
        dispatch_status=status,
    )
    db_session.add(package)
    db_session.commit()
    return package


# ---------------------------------------------------------------------------
# 单元：判定单一权威
# ---------------------------------------------------------------------------


def test_platform_operator_predicate_matrix(db_session):
    enterprise_lead = _enterprise_project_lead(db_session)
    legacy_lead = _legacy_platform_project_lead(db_session)
    admin = _admin(db_session)

    from fde_api.dispatch.access import is_dispatch_platform_operator

    # 企业身份（含企业 admin 以外的 project_lead）一律不是平台侧操作员
    assert is_dispatch_platform_operator(enterprise_lead) is False
    # 存量平台身份 project_lead 语义零变化
    assert is_dispatch_platform_operator(legacy_lead) is True
    # admin 恒平台侧
    assert is_dispatch_platform_operator(admin) is True
    # 底座一致：is_platform_identity 三态对齐
    assert is_platform_identity(enterprise_lead) is False
    assert is_platform_identity(legacy_lead) is True
    assert is_platform_identity(admin) is True


# ---------------------------------------------------------------------------
# 路由：企业身份的平台侧动作一律 403（修复前全部成功＝漏洞面）
# ---------------------------------------------------------------------------


def test_profiles_listing_forbidden_for_enterprise_project_lead(
    client, settings, db_session
):
    attacker = _enterprise_project_lead(db_session)
    response = client.get(
        "/api/v1/dispatch/profiles", headers=_auth_headers(settings, attacker)
    )
    assert response.status_code == 403


def test_disputes_listing_forbidden_for_enterprise_project_lead(
    client, settings, db_session
):
    attacker = _enterprise_project_lead(db_session)
    response = client.get(
        "/api/v1/dispatch/disputes", headers=_auth_headers(settings, attacker)
    )
    assert response.status_code == 403


def test_assign_offers_forbidden_for_enterprise_project_lead(
    client, settings, db_session
):
    attacker = _enterprise_project_lead(db_session)
    package = _published_package(db_session, status="published")
    response = client.post(
        f"/api/v1/dispatch/packages/{package.id}/offers",
        headers=_auth_headers(settings, attacker),
        json={"candidate_user_ids": [str(uuid4())]},
    )
    assert response.status_code == 403


def test_accept_forbidden_for_enterprise_project_lead(client, settings, db_session):
    attacker = _enterprise_project_lead(db_session)
    package = _published_package(db_session, status="offered")
    # 自称接单人：不再走平台侧旁路，回落「本人 ∧ delivery 授权」路径——
    # 无授权 ⇒ 404（与普通用户同路径，不泄露包存在性）
    response = client.post(
        f"/api/v1/dispatch/packages/{package.id}/accept",
        headers=_auth_headers(settings, attacker),
        json={"delivery_user_id": attacker.id},
    )
    assert response.status_code == 404
    # 冒充代他人接单：403
    other = _user(
        db_session, role="viewer", org=_enterprise_org(db_session), is_platform_user=False
    )
    package2 = _published_package(db_session, status="offered")
    response2 = client.post(
        f"/api/v1/dispatch/packages/{package2.id}/accept",
        headers=_auth_headers(settings, attacker),
        json={"delivery_user_id": other.id},
    )
    assert response2.status_code == 403


def test_withdraw_forbidden_for_enterprise_project_lead(client, settings, db_session):
    attacker = _enterprise_project_lead(db_session)
    package = _published_package(db_session, status="published")
    response = client.post(
        f"/api/v1/dispatch/packages/{package.id}/withdraw",
        headers=_auth_headers(settings, attacker),
    )
    assert response.status_code == 403


# ---------------------------------------------------------------------------
# 路由：存量平台身份与 admin 语义零变化
# ---------------------------------------------------------------------------


def test_profiles_listing_allowed_for_legacy_platform_project_lead(
    client, settings, db_session
):
    operator = _legacy_platform_project_lead(db_session)
    response = client.get(
        "/api/v1/dispatch/profiles", headers=_auth_headers(settings, operator)
    )
    assert response.status_code == 200


def test_profiles_listing_allowed_for_admin(client, settings, db_session):
    operator = _admin(db_session)
    response = client.get(
        "/api/v1/dispatch/profiles", headers=_auth_headers(settings, operator)
    )
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# 静态钉：dispatch 域禁止再裸判平台侧角色名（判定单一权威 = access 模块）
# ---------------------------------------------------------------------------


def test_dispatch_domain_has_no_raw_platform_role_checks():
    import pathlib

    dispatch_dir = (
        pathlib.Path(__file__).parent.parent / "src" / "fde_api" / "dispatch"
    )
    offenders: list[str] = []
    for path in sorted(dispatch_dir.glob("*.py")):
        if path.name == "access.py":
            continue  # 判定单一权威本体
        text = path.read_text(encoding="utf-8")
        for marker in (
            'not in ("admin", "project_lead")',
            'not in ("admin", "fde_engineer", "project_lead")',
            "_PLATFORM_ROLES",
        ):
            if marker in text:
                offenders.append(f"{path.name}: {marker}")
    assert not offenders, (
        "派单域平台侧判定只许经 access.is_dispatch_platform_operator"
        "（角色 ∧ 平台身份，审计 P0-1）；以下文件仍裸判角色名：\n"
        + "\n".join(offenders)
    )
