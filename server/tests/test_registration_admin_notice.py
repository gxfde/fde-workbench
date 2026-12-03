"""注册管理员通知（PR #626 补强，2026-12-03）：三态行为钉。

验收钉：
1. **sent**：配置 `FDE_REGISTRATION_ADMIN_NOTIFY_EMAIL` ⇒ 每单新注册向该邮箱
   发一封通知（收件人＝配置值，正文含注册入口/账号名/联系邮箱/状态/编号）。
2. **skipped**：未配置 ⇒ 不发通知（假 SES 只见验证邮件一封），注册不受影响。
3. **best-effort**：发信通道故障（`send_email` 抛 `MailingServiceError`）⇒
   注册仍 201、账号已建、验证邮件照发——通知失败不阻塞注册（docstring 承诺）。
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from conftest import _FakeRedis
from fde_api.auth.models import User
from fde_api.mailing.service import MailingServiceError, send_email

REG_URL = "/api/v1/auth/register/{entry}"
ADMIN_NOTIFY_EMAIL = "ops-admin@example.com"


class _FakeSes:
    """内存假 SES 客户端：捕获发送调用（同 test_registration_surface 惯例）。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def send_text(self, *, sender: str, recipient: str, subject: str, body: str) -> str:
        self.calls.append(
            {"sender": sender, "recipient": recipient, "subject": subject, "body": body}
        )
        return f"ses-msg-{len(self.calls)}"


@pytest.fixture
def notice_app(app, monkeypatch, request):
    """注册面开（三条件）＋假 SES＋假 Redis；admin_notify_email 按用例标记注入。"""
    fake = _FakeSes()
    monkeypatch.setattr(
        "fde_api.mailing.service.create_ses_client", lambda settings: fake
    )
    notify_email = getattr(request, "param", ADMIN_NOTIFY_EMAIL) or ""
    app.config["SETTINGS"] = app.config["SETTINGS"].model_copy(
        update={
            "registration_enabled": True,
            "ses_enabled": True,
            "public_base_url": "https://fde.example.com",
            "ses_send_subdomain": "mail.somwyn.com",
            "ses_from_address": "no-reply@mail.somwyn.com",
            "registration_admin_notify_email": notify_email,
        }
    )
    app.extensions["fde_api_redis"] = _FakeRedis()
    app.extensions["registration_fake_ses"] = fake
    return app


@pytest.fixture
def notice_client(notice_app):
    return notice_app.test_client()


def _register(client, entry: str = "founder") -> dict:
    email = f"reg.{uuid4().hex[:10]}@example.com"
    payload = {
        "username": f"reg.{uuid4().hex[:10]}",
        "display_name": "注册人甲",
        "password": "Registrant!Pass2026",
        "email": email,
    }
    response = client.post(REG_URL.format(entry=entry), json=payload)
    assert response.status_code == 201, response.get_json()
    data = response.get_json()["data"]
    assert data["verification_email"]["status"] == "sent"
    return data


def _notice_calls(fake: _FakeSes) -> list[dict[str, str]]:
    """通知邮件＝收件人为管理员邮箱的那几封（验证邮件发给注册人，天然区分）。"""
    return [c for c in fake.calls if c["recipient"] == ADMIN_NOTIFY_EMAIL]


def test_admin_notice_sent_with_contact_email(notice_client, notice_app):
    data = _register(notice_client)
    fake = notice_app.extensions["registration_fake_ses"]
    notices = _notice_calls(fake)
    assert len(notices) == 1, "每单新注册恰发一封管理员通知"
    notice = notices[0]
    assert "新注册通知" in notice["subject"]
    assert f"联系邮箱：{data['email']}" in notice["body"], "正文带注册方联系邮箱"
    assert f"账号名：{data['username']}" in notice["body"]
    assert "注册入口：founder" in notice["body"]
    assert "当前状态：pending_email" in notice["body"]
    assert f"注册编号：{data['user_id']}" in notice["body"]


@pytest.mark.parametrize("notice_app", [""], indirect=True)
def test_admin_notice_skipped_when_unconfigured(notice_client, notice_app):
    data = _register(notice_client)
    fake = notice_app.extensions["registration_fake_ses"]
    assert [call["recipient"] for call in fake.calls] == [data["email"]], (
        "未配置管理员邮箱时只发注册人的验证邮件"
    )


def test_admin_notice_failure_does_not_block_registration(
    notice_client, notice_app, monkeypatch, db_session
):
    failed_recipients = []

    def _send_email(**kwargs):
        if kwargs["recipient"] == ADMIN_NOTIFY_EMAIL:
            failed_recipients.append(kwargs["recipient"])
            raise MailingServiceError("throttle", "SMTP 连接失败。", 429)
        return send_email(**kwargs)

    monkeypatch.setattr("fde_api.registration.service.send_email", _send_email)
    data = _register(notice_client)  # 内部断言 201 且验证邮件 sent
    assert failed_recipients == [ADMIN_NOTIFY_EMAIL], "通知故障分支必须执行"
    fake = notice_app.extensions["registration_fake_ses"]
    assert [call["recipient"] for call in fake.calls] == [data["email"]]
    user = db_session.execute(
        select(User).where(User.id == data["user_id"])
    ).scalar_one()
    assert user.email_verified_at is None
    assert user.registration_state == "pending_email"
