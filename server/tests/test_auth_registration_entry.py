"""R3·B-5（2026-12-05）：login/me 透出 ``registration_entry``。

M3a 评审承诺字段（「login/me 透出 registration_entry——否则前端分不清
viewer 是谁」）落地钉：注册账号返回其入口（founder/deliverer/partner/
enterprise）；存量/admin 建号账号无 registration 行 ⇒ null。前端 B-5
角色首屏引导据此区分 viewer 身份，不改角色矩阵。
"""
from __future__ import annotations

from uuid import uuid4

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.auth.tokens import issue_access_token
from fde_api.registration.models import UserRegistration

from conftest import INITIAL_PASSWORD


def _make_user(db_session, *, username: str, role: str) -> User:
    user = User(
        username=f"{username}.{uuid4().hex[:8]}",
        display_name=username,
        role=role,
        password_hash=hash_password(INITIAL_PASSWORD),
        must_change_password=False,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    return user


def _auth_headers(settings, user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_access_token(user, settings)}"}


def test_me_exposes_registration_entry_for_registered_user(
    client, settings, db_session
):
    user = _make_user(db_session, username="ent.founder", role="viewer")
    db_session.add(
        UserRegistration(
            user_id=user.id,
            entry="founder",
        )
    )
    db_session.commit()

    response = client.get("/api/v1/auth/me", headers=_auth_headers(settings, user))
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["registration_entry"] == "founder"
    assert data["registration_state"] in ("active", "pending_email", None)


def test_me_registration_entry_null_for_account_without_registration_row(
    client, settings, db_session
):
    user = _make_user(db_session, username="legacy.admin", role="admin")

    response = client.get("/api/v1/auth/me", headers=_auth_headers(settings, user))
    assert response.status_code == 200
    assert response.get_json()["data"]["registration_entry"] is None


def test_login_payload_carries_registration_entry(client, settings, db_session):
    user = _make_user(db_session, username="ent.partner", role="viewer")
    user.registration_state = "active"
    db_session.add(
        UserRegistration(
            user_id=user.id,
            entry="partner",
        )
    )
    db_session.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={
            "username": user.username,
            "password": INITIAL_PASSWORD,
            "device_label": "test-runner",
        },
    )
    assert response.status_code == 200
    assert response.get_json()["data"]["user"]["registration_entry"] == "partner"
