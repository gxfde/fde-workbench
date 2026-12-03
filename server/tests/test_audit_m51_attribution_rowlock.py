"""★M-5.1（三仓审计 R1）：归属确认写入路径行锁——并发双确认只成功一次。

审计判据（docs/audit/三仓基线审计-…-2026-12-03.md §二 M-5.1）：
``attribution_service._load`` 此前 ``session.get`` 无 ``for_update``——
「已确认」判空与写入之间存在并发窗口，两个确认事务可同时读到旧态、双双
通过 409 闸并覆盖写入（后者覆盖 owner）。修复后写路径 `_load(for_update=True)`
行锁串行化：首事务持锁提交后，第二事务经 ``populate_existing`` 重读已确认态
⇒ 409 ``attribution_already_confirmed``；owner 恒为首个确认人。

11 个写原语（代录/确认/改派/保护期×2/售前/撮合/客户选择/结算/争议/撤回）
全部带锁；读路径 ``get_opportunity`` 不带锁（语义零变化）。
"""
from __future__ import annotations

import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.commercial.attribution_service import confirm_attribution
from fde_api.commercial.models import CommercialOpportunity
from fde_api.commercial.service import CommercialServiceError

from conftest import INITIAL_PASSWORD


def _sha(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def _user(username: str, role: str = "admin") -> User:
    return User(
        username=f"{username}.{uuid4().hex[:8]}",
        display_name=username,
        role=role,
        password_hash=hash_password(INITIAL_PASSWORD),
        must_change_password=False,
        is_active=True,
    )


def test_concurrent_attribution_confirmation_single_winner(app, db_session, engine):
    """并发双确认：首事务持锁胜出，第二事务阻塞后重读 ⇒ 409 且 owner 不被覆盖。"""
    admin = _user("m51.admin")
    owner_first = _user("m51.owner.a")
    owner_second = _user("m51.owner.b")
    db_session.add_all([admin, owner_first, owner_second])
    db_session.flush()
    opp = CommercialOpportunity(
        enterprise_code=f"m51 企业·制造·{uuid4().hex[:4]}",
        title="m51 行锁用商机",
        status="enterprise_confirmed",
        reported_by_user_id=admin.id,
        source_uri=f"fdeops://audit-m51/{uuid4().hex[:8]}.md",
        content_hash=_sha("m51"),
    )
    db_session.add(opp)
    db_session.commit()

    opp_id, admin_id = opp.id, admin.id
    first_owner_id, second_owner_id = owner_first.id, owner_second.id

    # 首事务：确认归属（flush 持行锁，事务未提交）
    confirm_attribution(
        db_session,
        actor=admin,
        opportunity_id=opp_id,
        owner_user_id=first_owner_id,
        attribution_uri="fdeops://audit-m51/first.pdf",
        attribution_hash=_sha("m51-first"),
        confirm_password=INITIAL_PASSWORD,
    )

    def confirm_second():
        with app.app_context(), Session(engine) as session, session.begin():
            actor = session.get(User, admin_id)
            confirm_attribution(
                session,
                actor=actor,
                opportunity_id=opp_id,
                owner_user_id=second_owner_id,
                attribution_uri="fdeops://audit-m51/second.pdf",
                attribution_hash=_sha("m51-second"),
                confirm_password=INITIAL_PASSWORD,
            )

    holder_pid = db_session.scalar(text("SELECT pg_backend_pid()"))

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(confirm_second)
        # 等第二事务真正在行锁上等待（pg_blocking_pids 指向首事务后端）
        deadline = monotonic() + 8
        while monotonic() < deadline and not future.done():
            db_session.execute(text("SELECT pg_stat_clear_snapshot()"))
            blocked = db_session.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                    "WHERE :pid = ANY(pg_blocking_pids(pg_stat_activity.pid)))"
                ),
                {"pid": holder_pid},
            )
            if blocked:
                break
            sleep(0.05)
        else:
            if not future.done():
                pytest.fail("第二个确认事务未在行锁上等待（锁未生效）")
        db_session.commit()  # 首事务提交释放锁

        with pytest.raises(CommercialServiceError) as error:
            future.result(timeout=15)
    assert (error.value.code, error.value.status) == ("attribution_already_confirmed", 409)

    db_session.expire_all()
    row = db_session.get(CommercialOpportunity, opp_id)
    assert row.attribution_owner_user_id == first_owner_id, "owner 被第二确认覆盖"
