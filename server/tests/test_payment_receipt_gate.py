"""H-01（三仓审计 R1）：回款写入口双人控制＋应收上限。

审计判据（docs/audit/三仓基线审计-代码架构风险与获客转化链路-2026-12-03.md §〇 H-01）：
- ``project_lead``（项目负责人本人）单独提交 403；
- 超应收额（amount + 0.01）返回 422 且库值未变；
- ``amount=0`` 占位里程碑拒绝非 0 回款（写死在代码里）；
- ``payment_updated`` 事件含 received_amount before/after；
- 密码确认复用 ``auth/confirm_throttle``（CR-047：5 次/15 分钟）——错码
  5 次后第 6 次尝试 429 ``too_many_attempts``（漏限流＝给密码爆破开新口）。

拍板（2026-12-03 任务书 §6-1）：②「记账人 ≠ 项目负责人 ＋ 密码」；
密码确认走 ``auth/confirm`` 单点原语（commercial/ 旧副本本轮不迁移）。
"""
from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.projects.payment_service import PaymentServiceError, update_payment
from fde_api.workbench.models import OperationEvent, Payment, Project

from conftest import INITIAL_PASSWORD

SHA256 = hashlib.sha256(b"h01-receipt-gate").hexdigest()


def _user(username: str, role: str = "admin") -> User:
    return User(
        username=f"{username}.{uuid4().hex[:8]}",
        display_name=username,
        role=role,
        password_hash=hash_password(INITIAL_PASSWORD),
        must_change_password=False,
        is_active=True,
    )


def _project(db_session, leader: User) -> Project:
    project = Project(
        project_code=f"H01-{uuid4().hex[:6].upper()}",
        name="h01 回款闸项目",
        enterprise_code=f"h01 企业·制造·{uuid4().hex[:4]}",
        planned_start_date=date(2026, 12, 1),
        planned_end_date=date(2027, 3, 1),
        leader_user_id=leader.id,
        template_snapshot={"industry_name": "制造业", "modules": []},
    )
    db_session.add(project)
    db_session.flush()
    return project


def _payment(
    db_session, project: Project, *, amount: str = "9000", received: bool = False,
    milestone_key: str = "G4",
) -> Payment:
    row = Payment(
        project_id=project.id,
        milestone_key=milestone_key,
        sow_type="b",
        collects="h01 里程碑",
        timing="按合同",
        amount=Decimal(amount),
        invoice_no=None,
        source_uri=f"fdeops://audit-h01/{project.project_code}/{milestone_key}",
        content_hash=SHA256,
    )
    if received:
        row.received_amount = Decimal(amount)
        row.received_at = date(2026, 10, 31)
    db_session.add(row)
    db_session.flush()
    return row


@pytest.fixture
def gate_context(db_session):
    """leader（project_lead）＋ 非 leader 的 admin（记账人）＋ 已建收款计划的项目。"""
    leader = _user("h01.leader", role="project_lead")
    recorder = _user("h01.recorder")
    db_session.add_all([leader, recorder])
    db_session.flush()
    project = _project(db_session, leader)
    payment = _payment(db_session, project, amount="9000", received=False)
    db_session.commit()
    return {"leader": leader, "recorder": recorder, "project": project, "payment": payment}


def _receipt_payload(**overrides):
    payload = {"received_amount": 9000, "received_at": "2026-12-01", "confirm_password": INITIAL_PASSWORD}
    payload.update(overrides)
    return payload


def _latest_payment_event(db_session):
    return db_session.scalar(
        select(OperationEvent)
        .where(OperationEvent.event_type == "payment_updated")
        .order_by(OperationEvent.occurred_at.desc(), OperationEvent.id.desc())
        .limit(1)
    )


def test_leader_cannot_record_own_receipt(gate_context, db_session):
    """判据①：project_lead 单独提交 403，库值不变。"""
    context = gate_context
    with pytest.raises(PaymentServiceError) as error:
        update_payment(
            actor=context["leader"], project_id=context["project"].id,
            milestone_key="G4", payload={"received_amount": 100, "confirm_password": INITIAL_PASSWORD},
        )
    assert error.value.code == "receipt_recorder_conflict"
    assert error.value.status == 403
    db_session.rollback()
    row = db_session.get(Payment, context["payment"].id)
    assert (row.received_amount, row.received_at) == (None, None)


def test_receipt_requires_password_and_rejects_wrong_code(gate_context, db_session):
    """判据②：非负责人可记账但必须携带密码——缺参 400 / 错码 403 且库值不变。"""
    context = gate_context
    with pytest.raises(PaymentServiceError) as missing:
        update_payment(
            actor=context["recorder"], project_id=context["project"].id,
            milestone_key="G4", payload={"received_amount": 100},
        )
    assert (missing.value.code, missing.value.status) == ("invalid_request", 400)

    with pytest.raises(PaymentServiceError) as wrong:
        update_payment(
            actor=context["recorder"], project_id=context["project"].id,
            milestone_key="G4", payload={"received_amount": 100, "confirm_password": "WrongPass!1"},
        )
    assert (wrong.value.code, wrong.value.status) == ("invalid_password", 403)
    db_session.rollback()
    row = db_session.get(Payment, context["payment"].id)
    assert row.received_amount is None


def test_receipt_above_contract_rejected_and_db_unchanged(gate_context, db_session):
    """判据③：超应收额 0.01 返回 422 receipt_exceeds_contract 且库值未变。"""
    context = gate_context
    with pytest.raises(PaymentServiceError) as error:
        update_payment(
            actor=context["recorder"], project_id=context["project"].id,
            milestone_key="G4",
            payload=_receipt_payload(received_amount="9000.01"),
        )
    assert (error.value.code, error.value.status) == ("receipt_exceeds_contract", 422)
    db_session.rollback()
    row = db_session.get(Payment, context["payment"].id)
    assert (row.received_amount, row.received_at) == (None, None)


def test_zero_amount_milestone_rejects_nonzero_receipt(gate_context, db_session):
    """判据④：amount=0 占位里程碑不收任何非 0 回款（写死在代码里）。

    P2-1（盲审 2026-12-03）：显式走 ``_receipt_payload(received_amount=1)`` 并
    断言 message——删掉零金额分支（只靠 amount>row.amount 兜底）本例必须转红。
    """
    context = gate_context
    placeholder = _payment(db_session, context["project"], amount="0", milestone_key="G8")
    db_session.commit()
    with pytest.raises(PaymentServiceError) as error:
        update_payment(
            actor=context["recorder"], project_id=context["project"].id,
            milestone_key="G8", payload=_receipt_payload(received_amount=1),
        )
    assert (error.value.code, error.value.status) == ("receipt_exceeds_contract", 422)
    assert "应收额为 0" in error.value.message
    db_session.rollback()
    row = db_session.get(Payment, placeholder.id)
    assert row.received_amount is None


def test_valid_receipt_writes_event_with_before_after(gate_context, db_session):
    """判据⑤：合法路径 200 且事件含 received_amount before/after（before=None）。"""
    context = gate_context
    data = update_payment(
        actor=context["recorder"], project_id=context["project"].id,
        milestone_key="G4", payload=_receipt_payload(),
    )
    assert Decimal(str(data["received_amount"])) == Decimal("9000.00")
    event = _latest_payment_event(db_session)
    assert event is not None
    changes = event.changes or {}
    assert changes["received_amount_before"] is None
    assert changes["received_amount"] == 9000.0


def test_receipt_correction_event_keeps_previous_value(gate_context, db_session):
    """改小已有回款同样过闸；事件 before 承载改前值（超收存量只能改小不能改大）。"""
    context = gate_context
    row = context["payment"]
    row.received_amount = Decimal("9000")
    row.received_at = date(2026, 10, 31)
    db_session.commit()
    data = update_payment(
        actor=context["recorder"], project_id=context["project"].id,
        milestone_key="G4", payload=_receipt_payload(received_amount=5000),
    )
    assert Decimal(str(data["received_amount"])) == Decimal("5000.00")
    event = _latest_payment_event(db_session)
    changes = event.changes or {}
    assert changes["received_amount_before"] == 9000.0
    assert changes["received_amount"] == 5000.0


def test_password_attempts_throttled(gate_context, db_session):
    """判据⑥：错码 5 次后第 6 次 429 too_many_attempts（复用 CR-047 同 key 同窗）。"""
    context = gate_context
    for _ in range(5):
        with pytest.raises(PaymentServiceError) as error:
            update_payment(
                actor=context["recorder"], project_id=context["project"].id,
                milestone_key="G4", payload={"received_amount": 100, "confirm_password": "WrongPass!1"},
            )
        assert error.value.code == "invalid_password"
    with pytest.raises(PaymentServiceError) as blocked:
        update_payment(
            actor=context["recorder"], project_id=context["project"].id,
            milestone_key="G4", payload={"received_amount": 100, "confirm_password": INITIAL_PASSWORD},
        )
    assert (blocked.value.code, blocked.value.status) == ("too_many_attempts", 429)


def test_received_at_only_backfill_also_gated(gate_context, db_session):
    """到账日补录（received_at-only）会全额自动回填实收 ⇒ 同属回款写面，同闸。"""
    context = gate_context
    with pytest.raises(PaymentServiceError) as error:
        update_payment(
            actor=context["leader"], project_id=context["project"].id,
            milestone_key="G4", payload={"received_at": "2026-12-01"},
        )
    assert error.value.code == "receipt_recorder_conflict"


def test_received_at_only_backfill_success_fills_full_amount(gate_context, db_session):
    """P2-2（盲审 2026-12-03）：received_at-only 成功路径＝全额自动回填＋事件 before=None。"""
    context = gate_context
    data = update_payment(
        actor=context["recorder"], project_id=context["project"].id,
        milestone_key="G4", payload={"received_at": "2026-12-01", "confirm_password": INITIAL_PASSWORD},
    )
    assert Decimal(str(data["received_amount"])) == Decimal("9000.00")
    db_session.expire_all()  # update_payment 在自管事务内提交，先过期身份映射再回读
    row = db_session.get(Payment, context["payment"].id)
    assert (row.received_amount, row.received_at.isoformat()) == (Decimal("9000.00"), "2026-12-01")
    event = _latest_payment_event(db_session)
    changes = event.changes or {}
    assert changes["received_amount_before"] is None
    assert changes["received_amount"] == 9000.0


def test_admin_as_leader_is_rejected_too(gate_context, db_session):
    """P2-5（盲审 2026-12-03）：拍板②无角色豁免——admin 兼任负责人同样 403。"""
    context = gate_context
    admin_leader = _user("h01.admin.leader")
    context["project"].leader_user_id = admin_leader.id
    db_session.add(admin_leader)
    db_session.commit()
    with pytest.raises(PaymentServiceError) as error:
        update_payment(
            actor=admin_leader, project_id=context["project"].id,
            milestone_key="G4", payload={"received_amount": 100, "confirm_password": INITIAL_PASSWORD},
        )
    assert (error.value.code, error.value.status) == ("receipt_recorder_conflict", 403)


def test_non_manage_member_still_forbidden(gate_context, db_session):
    """can_manage 之外的成员（viewer）不变：403 forbidden（闸不放宽可见面）。"""
    context = gate_context
    viewer = _user("h01.viewer", role="viewer")
    db_session.add(viewer)
    db_session.flush()
    from fde_api.workbench.models import ProjectMember

    db_session.add(ProjectMember(project_id=context["project"].id, user_id=viewer.id, role="viewer"))
    db_session.commit()
    with pytest.raises(PaymentServiceError) as error:
        update_payment(
            actor=viewer, project_id=context["project"].id,
            milestone_key="G4", payload={"received_amount": 100, "confirm_password": INITIAL_PASSWORD},
        )
    assert (error.value.code, error.value.status) == ("forbidden", 403)
