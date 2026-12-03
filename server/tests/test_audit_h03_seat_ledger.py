"""H-03（三仓审计 R1）：席位开通与收费互校＋台账判期。

审计判据（docs/audit/三仓基线审计-…-2026-12-03.md §〇 H-03）：
- 无台账行激活席位 409 ``seat_fee_ledger_required``（激活与收费互校，
  堵「不写台账免费开通 ⇒ 收入漏记」）；
- 台账路径判期：13 个月前的 ``seat_fee`` 行不再支撑拉单资格（报备 403）；
  续费落第二行即重置时钟；
- 席位 ``active`` 且未过期的 entitlement 路径①零变化。

红线：本闸只加结构互校（测试一律 fake 种子），§17-1「真实计费激活」六道闸
零变化——本闸不产生任何收费动作；存量「active 无台账行」用户处置归 OWNER
（任务书 §6-2 未拍板，进度账挂账跟踪）。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.commercial.attribution_service import _require_sourcer_seat
from fde_api.commercial.models import CommercialRevenueLedger
from fde_api.commercial.service import (
    CommercialServiceError,
    activate_seat,
)

from conftest import INITIAL_PASSWORD, seed_seat_fee_ledger_row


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
def h03_context(db_session):
    admin = _user("h03.admin")
    target = _user("h03.target", role="fde_engineer")
    db_session.add_all([admin, target])
    db_session.commit()
    return {"admin": admin, "target": target}


def _activate(db_session, context, expires_at="2027-12-31T00:00:00Z"):
    return activate_seat(
        db_session,
        actor=context["admin"],
        user_id=context["target"].id,
        seat_source="bootcamp_practical",
        expires_at=expires_at,
        confirm_password=INITIAL_PASSWORD,
    )


def test_activation_without_ledger_row_rejected(h03_context, db_session):
    """判据①：无未作废 seat_fee 台账行 ⇒ 激活 409（免费开通口子封死）。"""
    with pytest.raises(CommercialServiceError) as error:
        _activate(db_session, h03_context)
    assert (error.value.code, error.value.status) == ("seat_fee_ledger_required", 409)
    db_session.rollback()


def test_activation_with_ledger_row_succeeds(h03_context, db_session):
    """判据②：先记账后激活——有未作废 seat_fee 行即放行。"""
    context = h03_context
    seed_seat_fee_ledger_row(db_session, context["target"].id)
    data = _activate(db_session, context)
    assert data["entitlement"]["subscription"]["seat_status"] == "active"


def test_voided_ledger_row_does_not_unlock_activation(h03_context, db_session):
    """判据③：作废行不算数（voided 不支撑互校）——只有作废行仍 409。"""
    context = h03_context
    seed_seat_fee_ledger_row(db_session, context["target"].id, status="voided")
    with pytest.raises(CommercialServiceError) as error:
        _activate(db_session, context)
    assert error.value.code == "seat_fee_ledger_required"
    db_session.rollback()


# ---------------------------------------------------------------------------
# 拉单资格台账判期（_require_sourcer_seat 路径②一年有效期）
# ---------------------------------------------------------------------------


def test_sourcer_seat_fresh_ledger_row_passes(h03_context, db_session):
    """一年内 seat_fee 行 ⇒ 路径②放行（判据：报备资格成立）。"""
    context = h03_context
    seed_seat_fee_ledger_row(db_session, context["target"].id)
    db_session.commit()
    _require_sourcer_seat(db_session, context["target"])  # 不抛即通过


def test_sourcer_seat_thirteen_month_old_row_rejected(h03_context, db_session):
    """判据④：13 个月前的 seat_fee 行 ⇒ 403（一笔 3980 不再终身拉单）。"""
    context = h03_context
    stale = datetime.now(timezone.utc) - timedelta(days=395)
    seed_seat_fee_ledger_row(db_session, context["target"].id, occurred_at=stale)
    db_session.commit()
    with pytest.raises(CommercialServiceError) as error:
        _require_sourcer_seat(db_session, context["target"])
    assert (error.value.code, error.value.status) == ("opportunity_reporter_seat_required", 403)


def test_sourcer_seat_renewal_second_row_resets_clock(h03_context, db_session):
    """判据⑤：续费生成第二行——旧行超期、新行一年内 ⇒ 放行。"""
    context = h03_context
    stale = datetime.now(timezone.utc) - timedelta(days=395)
    seed_seat_fee_ledger_row(db_session, context["target"].id, occurred_at=stale)
    seed_seat_fee_ledger_row(db_session, context["target"].id)  # 续费行
    db_session.commit()
    _require_sourcer_seat(db_session, context["target"])


def test_sourcer_seat_active_entitlement_path_unchanged(h03_context, db_session):
    """路径①零变化：entitlement active 未过期即放行——即使台账行已作废。"""
    context = h03_context
    seed = seed_seat_fee_ledger_row(db_session, context["target"].id)
    _activate(db_session, context)  # 先种子再激活（互校）
    seed.status = "voided"  # 作废台账行：拉单资格仍由 entitlement 路径①支撑
    db_session.commit()
    _require_sourcer_seat(db_session, context["target"])


def test_seat_rows_are_annual_subscription_amount(h03_context, db_session):
    """种子行金额为年度席位订阅档（fake 断言：3980），口径防漂移。"""
    context = h03_context
    row = seed_seat_fee_ledger_row(db_session, context["target"].id)
    db_session.commit()
    stored = db_session.scalar(
        select(CommercialRevenueLedger).where(CommercialRevenueLedger.id == row.id)
    )
    assert stored is not None
    assert stored.subject_type == "seat_fee"
    assert stored.amount == Decimal("3980.00")
