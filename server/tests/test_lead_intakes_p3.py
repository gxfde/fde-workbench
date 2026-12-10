"""漏斗-3 P3：诊断认领→池 ／ 立项→转化 机械钉。

覆盖范围：
1. 认领生效 ⇒ lead_intakes 中有 source='diag_claim' 行且 diag_claim_id 正确
2. 认领驳回 ⇒ 不落线索行（原子性）
3. 有同 USCC 已有行时合并（计数递增 + 补写 diag_claim_id）
4. 立项带 lead_intake_id ⇒ converted_type='project' + converted_id 回写 + 状态推 converted
5. 不带 lead_intake_id 立项 ⇒ lead_intakes 无变化（向后兼容）
6. 对 converted/rejected 终态线索调用转化 ⇒ 409
7. 包环检查：leads.service 顶层无 diagnostics / projects 导入（purity 钉）
"""
from __future__ import annotations

import ast
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.auth.tokens import issue_access_token
from fde_api.leads.models import LeadIntake
from fde_api.workbench.seed import GENERIC_TEMPLATE_KEY, seed_workbench
from fde_api.workbench.models import IndustryTemplate, IndustryTemplateVersion

from conftest import INITIAL_PASSWORD

# ── 诊断链路共用常量（与 test_diagnostics_lead_claims.py 保持一致）──────
from test_diagnostics_lead_claims import (
    DIAGNOSTIC_READY,
    FIRST_SCREEN_READY,
    STAFF_IP,
    TOKEN_HEADER,
    _accept,
    _claim,
    _lead,
    _make_user,
    _reject,
)

LEADS_PREFIX = "/api/v1/diagnostics/leads"
REPO_ROOT = Path(__file__).resolve().parents[2]


# ── 夹具 ──────────────────────────────────────────────────────────────────


@pytest.fixture
def diag_app(app):
    """打开诊断面（同 test_diagnostics_lead_claims 夹具）。"""
    from test_diagnostics_mvp import _FakeRedis  # noqa: F401

    app.config["SETTINGS"] = app.config["SETTINGS"].model_copy(
        update={"diagnostics_enabled": True, "diagnostics_rate_fail_closed": True}
    )
    app.extensions["fde_api_redis"] = _FakeRedis()
    return app


@pytest.fixture
def diag_client(diag_app):
    return diag_app.test_client()


@pytest.fixture
def admin_headers(diag_app, db_session, settings):
    _user, headers = _make_user(db_session, settings, role="admin")
    return headers


@pytest.fixture
def member_headers(diag_app, db_session, settings):
    _user, headers = _make_user(db_session, settings, role="r2_entrepreneur")
    return headers


@pytest.fixture
def published_template(db_session):
    seed_workbench(db_session)
    db_session.commit()
    return db_session.scalar(
        select(IndustryTemplateVersion)
        .join(IndustryTemplate)
        .where(
            IndustryTemplateVersion.status == "published",
            IndustryTemplate.template_key == GENERIC_TEMPLATE_KEY,
        )
    )


def _create_leader(db_session, settings):
    user = User(
        username=f"leader.{uuid4().hex[:8]}",
        display_name="leader",
        role="project_lead",
        password_hash=hash_password(INITIAL_PASSWORD),
        must_change_password=False,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    headers = {"Authorization": f"Bearer {issue_access_token(user, settings)}"}
    return user, headers


def _create_admin(db_session, settings):
    user = User(
        username=f"admin.proj.{uuid4().hex[:8]}",
        display_name="admin",
        role="admin",
        password_hash=hash_password(INITIAL_PASSWORD),
        must_change_password=False,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    headers = {"Authorization": f"Bearer {issue_access_token(user, settings)}"}
    return user, headers


def _make_project(client, headers, template, leader_user, **overrides):
    payload = {
        "name": f"P3 测试项目·{uuid4().hex[:6]}",
        "enterprise_code": f"测试企业·{uuid4().hex[:8]}",
        "template_version_id": template.id,
        "leader_user_id": leader_user.id,
        "planned_start_date": "2026-08-21",
        "module_keys": ["pre_diagnosis", "pov"],
    }
    payload.update(overrides)
    resp = client.post("/api/v1/projects", json=payload, headers=headers)
    return resp


# ── 测试 1：认领生效 ⇒ lead_intakes 有 diag_claim 行 ──────────────────


def test_accept_claim_creates_lead_intake(diag_client, db_session, settings):
    """认领生效（accept）时同事务写 lead_intakes(source='diag_claim')。"""
    _user, member_hdrs = _make_user(db_session, settings, role="r2_entrepreneur")
    _adm, admin_hdrs = _make_user(db_session, settings, role="admin")

    lead = _lead(diag_client)
    claim_resp = _claim(diag_client, member_hdrs, lead["id"])
    assert claim_resp.status_code == 201, claim_resp.get_json()
    claim = claim_resp.get_json()["data"]

    # 认领前 lead_intakes 表无此 claim_id 行
    before = db_session.scalars(
        select(LeadIntake).where(LeadIntake.diag_claim_id == claim["id"])
    ).all()
    assert before == []

    accept_resp = _accept(diag_client, admin_hdrs, claim["id"], {"decision_note": "P3 测试通过"})
    assert accept_resp.status_code == 200, accept_resp.get_json()

    # 认领生效后有且仅有一行
    db_session.expire_all()
    rows = db_session.scalars(
        select(LeadIntake).where(LeadIntake.diag_claim_id == claim["id"])
    ).all()
    assert len(rows) == 1
    intake = rows[0]
    assert intake.source == "diag_claim"
    assert intake.status == "pooled"
    assert intake.diag_claim_id == claim["id"]


# ── 测试 2：认领驳回 ⇒ 不落线索行 ────────────────────────────────────────


def test_reject_claim_does_not_create_lead_intake(diag_client, db_session, settings):
    """认领驳回（reject）：事务原子性——线索行不落。"""
    _user, member_hdrs = _make_user(db_session, settings, role="r2_entrepreneur")
    _adm, admin_hdrs = _make_user(db_session, settings, role="admin")

    lead = _lead(diag_client)
    claim_resp = _claim(diag_client, member_hdrs, lead["id"])
    assert claim_resp.status_code == 201
    claim = claim_resp.get_json()["data"]

    reject_resp = _reject(diag_client, admin_hdrs, claim["id"], {"decision_note": "不在范围"})
    assert reject_resp.status_code == 200, reject_resp.get_json()

    db_session.expire_all()
    rows = db_session.scalars(
        select(LeadIntake).where(LeadIntake.diag_claim_id == claim["id"])
    ).all()
    assert rows == [], "驳回时不应写 lead_intakes 行"


# ── 测试 3：同 USCC 已有行时合并 ──────────────────────────────────────────


def test_accept_claim_merges_existing_uscc_intake(db_session):
    """record_diag_claim_lead：已有同 USCC 行时合并（计数递增 + 补写 diag_claim_id）。"""
    from fde_api.leads.service import record_diag_claim_lead

    test_uscc = "91330000MA2YTEST01"
    # 预置一行（contact_form 来源，模拟已有同 USCC 线索）
    existing = LeadIntake(
        source="contact_form",
        status="new",
        uscc=test_uscc,
        contact_name="原始联系人",
        contact_channel="existing@example.com",
        submit_count=1,
    )
    db_session.add(existing)
    db_session.flush()
    original_id = existing.id

    fake_claim_id = str(uuid4())
    result = record_diag_claim_lead(
        db_session,
        diag_claim_id=fake_claim_id,
        contact_name="新联系人",
        contact_channel="new@example.com",
        subject_key=test_uscc,
        uscc=test_uscc,
    )
    db_session.flush()

    # 返回的是原有行（合并）
    assert result.id == original_id
    assert result.submit_count == 2
    assert result.diag_claim_id == fake_claim_id
    assert result.contact_name == "新联系人"

    # 表中只有一行（无新增）
    all_rows = db_session.scalars(
        select(LeadIntake).where(LeadIntake.uscc == test_uscc)
    ).all()
    assert len(all_rows) == 1


# ── 测试 4：立项带 lead_intake_id ⇒ 转化回写 ─────────────────────────────


def test_create_project_with_lead_intake_id_converts_intake(
    diag_client, db_session, settings, published_template
):
    """立项携带 lead_intake_id ⇒ converted_type='project' + converted_id + status='converted'。"""
    _user, member_hdrs = _make_user(db_session, settings, role="r2_entrepreneur")
    _adm, admin_hdrs = _make_user(db_session, settings, role="admin")

    # 先走认领链路产生一个 pooled 的 diag_claim 行
    lead = _lead(diag_client)
    claim_resp = _claim(diag_client, member_hdrs, lead["id"])
    assert claim_resp.status_code == 201
    claim = claim_resp.get_json()["data"]
    accept_resp = _accept(diag_client, admin_hdrs, claim["id"], {"decision_note": "P3 转化测试"})
    assert accept_resp.status_code == 200

    db_session.expire_all()
    intake = db_session.scalars(
        select(LeadIntake).where(LeadIntake.diag_claim_id == claim["id"])
    ).first()
    assert intake is not None
    intake_id = intake.id

    # 立项时传入 lead_intake_id
    _proj_leader, proj_admin_hdrs = _create_admin(db_session, settings)
    _leader_user, _ = _create_leader(db_session, settings)
    proj_resp = _make_project(
        diag_client,
        proj_admin_hdrs,
        published_template,
        _leader_user,
        lead_intake_id=intake_id,
    )
    assert proj_resp.status_code == 201, proj_resp.get_data(as_text=True)
    project_id = proj_resp.get_json()["data"]["id"]

    # 验证回写
    db_session.expire_all()
    intake = db_session.get(LeadIntake, intake_id)
    assert intake.status == "converted"
    assert intake.converted_type == "project"
    assert intake.converted_id == project_id


# ── 测试 5：不带 lead_intake_id 立项 ⇒ lead_intakes 无变化 ───────────────


def test_create_project_without_lead_intake_id_is_backward_compatible(
    diag_client, db_session, settings, published_template
):
    """不传 lead_intake_id 立项时，lead_intakes 表不受影响（向后兼容）。"""
    _proj_admin, proj_admin_hdrs = _create_admin(db_session, settings)
    _leader_user, _ = _create_leader(db_session, settings)

    count_before = db_session.scalar(
        select(LeadIntake).with_only_columns(__import__("sqlalchemy").func.count())
    )

    proj_resp = _make_project(diag_client, proj_admin_hdrs, published_template, _leader_user)
    assert proj_resp.status_code == 201, proj_resp.get_data(as_text=True)

    db_session.expire_all()
    count_after = db_session.scalar(
        select(LeadIntake).with_only_columns(__import__("sqlalchemy").func.count())
    )
    assert count_after == count_before


# ── 测试 6：终态线索调用转化 ⇒ 409 ──────────────────────────────────────


def test_convert_terminal_intake_raises_409(db_session):
    """已 converted/rejected 终态线索调用 convert_lead_to_project ⇒ 409。"""
    from fde_api.leads.service import LeadIntakeServiceError, convert_lead_to_project

    for terminal_status in ("converted", "rejected"):
        intake = LeadIntake(
            source="diag_claim",
            status=terminal_status,
            submit_count=1,
        )
        db_session.add(intake)
        db_session.flush()

        with pytest.raises(LeadIntakeServiceError) as exc_info:
            convert_lead_to_project(
                db_session,
                intake_id=intake.id,
                project_id=str(uuid4()),
            )
        assert exc_info.value.status == 409
        assert exc_info.value.code == "intake_terminal"

        db_session.expunge(intake)


# ── 测试 7：包环检查 ⇒ leads/service.py 顶层无 diagnostics / projects 导入 ─


def test_leads_service_has_no_top_level_circular_imports():
    """purity 钉：leads.service 顶层无 diagnostics / projects 顶层导入（包环防范）。"""
    service_path = REPO_ROOT / "server" / "src" / "fde_api" / "leads" / "service.py"
    source = service_path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    forbidden_modules = {"fde_api.diagnostics", "fde_api.projects"}
    for node in ast.walk(tree):
        # 只检查顶层语句中的 import（函数体内的懒导入允许）
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            # ast.walk 包含所有层级；通过检查父节点是否是 Module 来甄别顶层
            # 实际上 ast.walk 不直接携带父节点，改用行级判断：
            # 顶层 import 的 col_offset == 0
            if node.col_offset != 0:
                continue
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for forbidden in forbidden_modules:
                    assert not module.startswith(forbidden), (
                        f"leads.service 顶层导入了 {module}，会引入循环依赖（包环防范失效）。"
                        f" 请改为函数内懒导入。"
                    )
            else:
                for alias in node.names:
                    for forbidden in forbidden_modules:
                        assert not alias.name.startswith(forbidden), (
                            f"leads.service 顶层导入了 {alias.name}，会引入循环依赖。"
                        )
