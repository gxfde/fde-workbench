"""H-02＋★DB-约束洞（三仓审计 R1）：台账幂等键＋作废/冲正＋两处部分唯一。

审计判据（docs/audit/三仓基线审计-…-2026-12-03.md §〇 H-02 / §九 约束洞）：
- 同 ``payment_id`` 二次记账 409 ``duplicate_ledger_entry`` 且总额不变；
- 作废留「谁/何时/原因」（行上 ``voided_by/at/reason`` ＋事件）；
- ``voided`` 单向不可复活（409）；``reconciled`` 不可直接作废；
- 冲正行「同额正数＋指向原行（``reversal_of_id``）」且只能指向已作废原行；
- 月度对账合计口径已筛 ``status != 'voided'``——作废后原行退出合计；
- ``lead_diagnostic_claims`` 并发双 pending 只成一条（DB 部分唯一兜底）；
- ``project_research_subjects`` 归档后同键可重建（部分唯一只锁 active 行）。

迁移前置（任务书 R1-2）：2026-12-03 活库只读三条查重全零，直接建约束无回填风险。
"""
from __future__ import annotations

import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.commercial.ledger_service import (
    CommercialServiceError,
    record_revenue_entry,
    reconcile_revenue,
    void_revenue_entry,
)
from fde_api.commercial.models import CommercialRevenueLedger
from fde_api.diagnostics.models import LeadDiagnosticClaim
from fde_api.research.models import ProjectResearchSubject
from fde_api.workbench.models import Payment, Project

from conftest import INITIAL_PASSWORD

SHA256 = hashlib.sha256(b"h02-ledger").hexdigest()
LINE_ITEM = "software_subscription"  # 归属矩阵：software_subscription → seat_fee


def _user(username: str, role: str = "admin") -> User:
    return User(
        username=f"{username}.{uuid4().hex[:8]}",
        display_name=username,
        role=role,
        password_hash=hash_password(INITIAL_PASSWORD),
        must_change_password=False,
        is_active=True,
    )


@pytest.fixture
def h02_context(db_session):
    admin = _user("h02.admin")
    db_session.add(admin)
    db_session.flush()
    project = Project(
        project_code=f"H02-{uuid4().hex[:6].upper()}",
        name="h02 台账项目",
        enterprise_code=f"h02 企业·制造·{uuid4().hex[:4]}",
        planned_start_date=date(2026, 12, 1),
        planned_end_date=date(2027, 3, 1),
        leader_user_id=admin.id,
        template_snapshot={"industry_name": "制造业", "modules": []},
    )
    db_session.add(project)
    db_session.flush()
    payment = Payment(
        project_id=project.id,
        milestone_key="G4",
        sow_type="b",
        collects="h02 里程碑",
        timing="按合同",
        amount=Decimal("9000.00"),
        received_amount=Decimal("9000.00"),
        received_at=date(2026, 12, 1),
        source_uri=f"fdeops://audit-h02/{project.project_code}/G4",
        content_hash=SHA256,
    )
    db_session.add(payment)
    db_session.commit()
    return {"admin": admin, "project": project, "payment": payment}


def _record(session, actor, payment, **overrides):
    payload = {
        "subject_type": "seat_fee",
        "line_item": LINE_ITEM,
        "payment_id": payment.id,
        "confirm_password": INITIAL_PASSWORD,
    }
    payload.update(overrides)
    return record_revenue_entry(session, actor=actor, **payload)


def test_duplicate_payment_line_entry_409_and_total_stable(h02_context, db_session):
    """判据①：同一 payment_id×同一名目二次记账 409，行数与总额不变。"""
    context = h02_context
    with db_session.begin():
        first = _record(db_session, context["admin"], context["payment"])
        assert first["changed"] is True
    with db_session.begin():
        with pytest.raises(CommercialServiceError) as error:
            _record(db_session, context["admin"], context["payment"])
        assert (error.value.code, error.value.status) == ("duplicate_ledger_entry", 409)
    rows = list(
        db_session.scalars(
            select(CommercialRevenueLedger).where(
                CommercialRevenueLedger.payment_id == context["payment"].id
            )
        )
    )
    assert len(rows) == 1
    assert sum(Decimal(row.amount) for row in rows) == Decimal("9000.00")


def test_void_requires_admin_password_and_reason(h02_context, db_session):
    """判据②：作废是 admin＋密码＋原因三闸——缺一即拒。"""
    context = h02_context
    with db_session.begin():
        entry = _record(db_session, context["admin"], context["payment"])["entry"]
        entry_id = entry["id"]
    other_admin = _user("h02.viewer", role="viewer")  # 非 admin：_require_admin 必须先拦
    db_session.add(other_admin)
    db_session.commit()

    with db_session.begin():
        with pytest.raises(CommercialServiceError) as non_admin:
            void_revenue_entry(
                db_session, actor=other_admin, entry_id=entry_id,
                reason="测试作废", confirm_password=INITIAL_PASSWORD,
            )
        assert (non_admin.value.code, non_admin.value.status) == ("commercial_admin_required", 403)
    with db_session.begin():
        with pytest.raises(CommercialServiceError) as wrong_password:
            void_revenue_entry(
                db_session, actor=context["admin"], entry_id=entry_id,
                reason="测试作废", confirm_password="WrongPass!1",
            )
        assert (wrong_password.value.code, wrong_password.value.status) == ("invalid_password", 403)
    with db_session.begin():
        with pytest.raises(CommercialServiceError) as no_reason:
            void_revenue_entry(
                db_session, actor=context["admin"], entry_id=entry_id,
                reason="   ", confirm_password=INITIAL_PASSWORD,
            )
        assert (no_reason.value.code, no_reason.value.status) == ("invalid_request", 400)
    row = db_session.get(CommercialRevenueLedger, entry_id)
    assert row.status == "recorded"


def test_void_marks_who_when_reason_and_drops_from_reconcile(h02_context, db_session):
    """判据③：作废留「谁/何时/原因」；对账合计退出该行（作废后合计归零可查人）。"""
    context = h02_context
    with db_session.begin():
        entry = _record(db_session, context["admin"], context["payment"])["entry"]
        entry_id = entry["id"]
        summary_before = reconcile_revenue(db_session, actor=context["admin"])
        assert summary_before["subjects"]["seat_fee"]["total_amount"] == 9000.0
        void_revenue_entry(
            db_session, actor=context["admin"], entry_id=entry_id,
            reason="金额录错，按实收更正", confirm_password=INITIAL_PASSWORD,
        )
        summary_after = reconcile_revenue(db_session, actor=context["admin"])
    db_session.expire_all()
    row = db_session.get(CommercialRevenueLedger, entry_id)
    assert row.status == "voided"
    assert row.voided_by_user_id == context["admin"].id
    assert row.voided_at is not None
    assert row.void_reason == "金额录错，按实收更正"
    assert summary_after["subjects"].get("seat_fee", {}).get("total_amount", 0) == 0


def test_voided_is_terminal_and_reconciled_not_voidable(h02_context, db_session):
    """判据④：voided 单向不可复活；reconciled 行不可直接作废。"""
    context = h02_context
    with db_session.begin():
        entry_id = _record(db_session, context["admin"], context["payment"])["entry"]["id"]
        void_revenue_entry(
            db_session, actor=context["admin"], entry_id=entry_id,
            reason="首次作废", confirm_password=INITIAL_PASSWORD,
        )
        with pytest.raises(CommercialServiceError) as again:
            void_revenue_entry(
                db_session, actor=context["admin"], entry_id=entry_id,
                reason="二次作废应被拒", confirm_password=INITIAL_PASSWORD,
            )
        assert (again.value.code, again.value.status) == ("revenue_entry_already_voided", 409)

    reconciled_row = CommercialRevenueLedger(
        subject_type="seat_fee",
        line_item="usage",
        status="reconciled",
        amount=Decimal("100.00"),
        package_code="bootcamp_practical",  # 关联 CHECK：科目行至少挂一个关联对象
        source_uri="fdeops://audit-h02/reconciled-fixture",
        content_hash=SHA256,
        recorded_by_user_id=context["admin"].id,
    )
    db_session.add(reconciled_row)
    db_session.commit()
    with db_session.begin():
        with pytest.raises(CommercialServiceError) as locked:
            void_revenue_entry(
                db_session, actor=context["admin"], entry_id=reconciled_row.id,
                reason="对账行不可直接作废", confirm_password=INITIAL_PASSWORD,
            )
        assert (locked.value.code, locked.value.status) == ("revenue_entry_not_voidable", 409)


def test_reversal_row_must_point_at_voided_original(h02_context, db_session):
    """判据⑤：冲正行指向已作废原行（指向未作废行 409；作废后冲正行可落）。"""
    context = h02_context
    with db_session.begin():
        entry_id = _record(db_session, context["admin"], context["payment"])["entry"]["id"]
        with pytest.raises(CommercialServiceError) as early:
            _record(
                db_session, context["admin"], context["payment"],
                line_item="enterprise_subscription",  # 换名目绕开幂等键，只验冲正闸
                reversal_of_id=entry_id,
            )
        assert (early.value.code, early.value.status) == ("reversal_requires_voided_original", 409)
        void_revenue_entry(
            db_session, actor=context["admin"], entry_id=entry_id,
            reason="金额录错", confirm_password=INITIAL_PASSWORD,
        )
        reversal = _record(
            db_session, context["admin"], context["payment"],
            line_item="enterprise_subscription",
            reversal_of_id=entry_id,
        )["entry"]
    db_session.expire_all()
    assert reversal["reversal_of_id"] == entry_id
    original = db_session.get(CommercialRevenueLedger, entry_id)
    assert original.status == "voided"
    linked = db_session.scalar(
        select(CommercialRevenueLedger).where(
            CommercialRevenueLedger.reversal_of_id == entry_id
        )
    )
    assert linked is not None and linked.status == "recorded"


def test_subjects_partial_unique_allows_recreate_after_archive(db_session, h02_context):
    """★判据⑥：active 行占键、归档让位后同键可重建（部分唯一只锁 active）。"""
    context = h02_context
    first = ProjectResearchSubject(
        project_id=context["project"].id,
        subject_type="company",
        subject_key=f"company-{uuid4().hex[:8]}",
        name="首个同键对象",
    )
    db_session.add(first)
    db_session.commit()

    duplicate = ProjectResearchSubject(
        project_id=context["project"].id,
        subject_type="company",
        subject_key=first.subject_key,
        name="同键第二个 active 行",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()  # 只丢弃 duplicate 的插入，first 已提交不受影响

    first.status = "archived"  # 归档让位
    db_session.commit()
    recreated = ProjectResearchSubject(
        project_id=context["project"].id,
        subject_type="company",
        subject_key=first.subject_key,
        name="归档后同键重建",
    )
    db_session.add(recreated)
    db_session.flush()  # 不抛 IntegrityError 即通过
    db_session.rollback()


# ---------------------------------------------------------------------------
# ★claims 并发：读-判-写窗口由 DB 部分唯一兜底——并发双认领只成一条 pending
# ---------------------------------------------------------------------------

LEADS_PREFIX = "/api/v1/diagnostics/leads"


@pytest.fixture
def diag_app(app):
    """打开诊断面（部署闸开）＋假 Redis（与 test_diagnostics_lead_claims 同款）。"""
    from conftest import _FakeRedis  # noqa: PLC0415

    app.config["SETTINGS"] = app.config["SETTINGS"].model_copy(
        update={"diagnostics_enabled": True, "diagnostics_rate_fail_closed": True}
    )
    app.extensions["fde_api_redis"] = _FakeRedis()
    return app


@pytest.fixture
def diag_client(diag_app):
    return diag_app.test_client()


def test_concurrent_claims_yield_single_pending(diag_client, db_session, settings):
    """★判据⑦：并发双认领恰一条成功、另一条 409 claim_in_flight，库里只一条 pending。"""
    from test_diagnostics_lead_claims import STAFF_IP  # noqa: PLC0415
    from test_diagnostics_lead_claims import _lead, _make_user  # noqa: PLC0415

    lead = _lead(diag_client)
    claimant_a, headers_a = _make_user(db_session, settings, role="admin", email=f"a{uuid4().hex[:6]}@t.cn")
    claimant_b, headers_b = _make_user(db_session, settings, role="admin", email=f"b{uuid4().hex[:6]}@t.cn")
    session_id = lead["id"]

    barrier = threading.Barrier(2, timeout=15)

    def post_claim(headers):
        with diag_client.application.test_client() as worker:
            barrier.wait()
            response = worker.post(
                f"{LEADS_PREFIX}/{session_id}/claims",
                json={"claimant_kind": "r2_entrepreneur"},
                headers=headers,
                environ_base={"REMOTE_ADDR": STAFF_IP},
            )
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(post_claim, (headers_a, headers_b), timeout=40))

    ok = sum(1 for code in statuses if code in (200, 201))
    rejected = statuses.count(409)
    assert (ok, rejected) == (1, 1), statuses
    pending = list(
        db_session.scalars(
            select(LeadDiagnosticClaim.id).where(
                LeadDiagnosticClaim.session_id == session_id,
                LeadDiagnosticClaim.status == "pending",
            )
        )
    )
    assert len(pending) == 1
