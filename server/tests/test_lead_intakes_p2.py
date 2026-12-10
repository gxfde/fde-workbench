"""漏斗-3 P2：注册→池——注册事务内同事务写 lead_intakes(source='registration')。

口径：register_account 四入口调用后，lead_intakes 表中必有对应行；
企业入口（USCC）跨来源去重；个人入口每条一行；事务原子性（失败不落线索）。
"""
from __future__ import annotations

import json
import os
import tempfile
import uuid

import pytest
from sqlalchemy import select

from fde_api.auth.models import User
from fde_api.leads.models import LeadIntake
from fde_api.registration.models import ENTRY_ENTERPRISE


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def uuid4_hex() -> str:
    return uuid.uuid4().hex[:12]


#: 过 mod-31 校验位的合成 USCC（同 quota_service 字符集/权重现算验证）。
VALID_USCC = "91330106MA2B4XXY9U"
#: 第二个合成 USCC（不同主体；mod-31 现算验证通过）。
VALID_USCC_2 = "91330109MA2B4X089U"


class _FakeSes:
    """注册面邮件通道的 Fake（同 test_commercial_enterprise_space 模式）。"""

    def __init__(self):
        self.calls: list = []

    def send_text(self, *a, **kw):
        self.calls.append((a, kw))
        return f"fake-ses-msg-{len(self.calls)}"


@pytest.fixture()
def _open_reg_gate(app, monkeypatch):
    """开放注册面部署闸（SES fake + registration_enabled + public_base_url）。"""
    fake = _FakeSes()
    monkeypatch.setattr("fde_api.mailing.service.create_ses_client", lambda settings: fake)
    app.config["SETTINGS"] = app.config["SETTINGS"].model_copy(
        update={
            "registration_enabled": True,
            "ses_enabled": True,
            "ses_send_subdomain": "mail.example.com",
            "ses_from_address": "no-reply@mail.example.com",
            "public_base_url": "https://fde.example.com",
        }
    )


def _reg_payload(
    entry: str = "founder",
    uscc: str | None = None,
) -> dict:
    suffix = uuid4_hex()
    payload: dict = {
        "username": f"p2tester.{suffix}",
        "display_name": f"P2 测试用户 {suffix}",
        "password": "TestPass!2345",
        "email": f"p2tester.{suffix}@example.com",
        "entry": entry,
    }
    if entry == ENTRY_ENTERPRISE:
        payload["subject_key"] = uscc or VALID_USCC
        payload["problem_description"] = "P2 测试企业注册"
    elif entry == "partner":
        payload["intake"] = {
            "org_name": f"测试合作机构{suffix}",
            "region_name": "华东",
        }
    return payload


def _post_register(client, payload: dict):
    entry = payload.pop("entry")
    return client.post(
        f"/api/v1/auth/register/{entry}",
        json=payload,
        content_type="application/json",
    )


def _intake_rows(db_session) -> list[LeadIntake]:
    return list(db_session.scalars(select(LeadIntake).order_by(LeadIntake.created_at)))


# ---------------------------------------------------------------------------
# 测试（部署闸已在 settings 夹具中设为开放状态）
# ---------------------------------------------------------------------------

def test_enterprise_registration_creates_lead_intake(client, db_session, _open_reg_gate):
    """企业注册成功 → lead_intakes 有一行 source='registration'，uscc 匹配。"""
    payload = _reg_payload(entry=ENTRY_ENTERPRISE, uscc=VALID_USCC)
    resp = _post_register(client, payload)
    assert resp.status_code == 201, resp.json

    rows = _intake_rows(db_session)
    reg_rows = [r for r in rows if r.source == "registration"]
    assert len(reg_rows) == 1
    row = reg_rows[0]
    assert row.uscc == VALID_USCC
    assert row.status == "new"
    assert row.registration_user_id is not None


def test_personal_registration_creates_lead_intake_without_uscc(client, db_session, _open_reg_gate):
    """个人入口（founder/deliverer/partner）注册 → lead_intakes 行无 USCC。"""
    for entry in ("founder", "deliverer", "partner"):
        payload = _reg_payload(entry=entry)
        resp = _post_register(client, payload)
        assert resp.status_code == 201, f"{entry}: {resp.json}"

    rows = _intake_rows(db_session)
    reg_rows = [r for r in rows if r.source == "registration"]
    assert len(reg_rows) == 3
    for row in reg_rows:
        assert row.uscc is None
        assert row.status == "new"
        assert row.registration_user_id is not None


def test_enterprise_registration_merges_with_existing_contact_form_lead(
    client, db_session, app, _open_reg_gate
):
    """企业注册时，同 USCC 已有 contact_form 行 → 合并（计数++，补 registration_user_id）。"""
    # 先用 P1 CLI 导入一条 contact_form 线索（同 USCC）
    cf_line = {
        "contact": "13800138000",
        "consent": True,
        "uscc": VALID_USCC_2,
    }
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".jsonl", delete=False, encoding="utf-8"
    ) as f:
        f.write(json.dumps(cf_line) + "\n")
        path = f.name
    try:
        runner = app.test_cli_runner()
        result = runner.invoke(
            app.cli,
            ["leads-import-contact-form", path],
            catch_exceptions=False,
        )
        assert result.exit_code == 0, result.output
    finally:
        os.unlink(path)

    rows_before = _intake_rows(db_session)
    cf_rows = [r for r in rows_before if r.uscc == VALID_USCC_2]
    assert len(cf_rows) == 1
    original_id = cf_rows[0].id
    assert cf_rows[0].submit_count == 1

    # 企业注册（同 USCC）→ 应合并到原行，不新建行
    payload = _reg_payload(entry=ENTRY_ENTERPRISE, uscc=VALID_USCC_2)
    resp = _post_register(client, payload)
    assert resp.status_code == 201, resp.json

    db_session.expire_all()
    rows_after = _intake_rows(db_session)
    uscc_rows = [r for r in rows_after if r.uscc == VALID_USCC_2]
    assert len(uscc_rows) == 1, "USCC 唯一——不应新建行"
    merged = uscc_rows[0]
    assert merged.id == original_id, "应是同一行"
    assert merged.submit_count == 2, "计数递增"
    assert merged.registration_user_id is not None, "补写 registration_user_id"


def test_lead_intake_registration_user_id_references_user(client, db_session, _open_reg_gate):
    """registration_user_id FK 正确指向 users 表中的真实用户行。"""
    payload = _reg_payload(entry="deliverer")
    resp = _post_register(client, payload)
    assert resp.status_code == 201, resp.json
    user_id_from_resp = resp.json["data"]["user_id"]

    rows = _intake_rows(db_session)
    reg_rows = [r for r in rows if r.source == "registration"]
    assert len(reg_rows) == 1
    row = reg_rows[0]
    assert row.registration_user_id == user_id_from_resp

    user = db_session.get(User, row.registration_user_id)
    assert user is not None, "FK 应指向真实用户"


def test_registration_failure_does_not_create_lead_intake(client, db_session, _open_reg_gate):
    """注册失败（如重复 email）→ lead_intakes 无行（事务原子性）。"""
    payload_a = _reg_payload(entry="founder")
    email = "shared.email.p2@example.com"
    payload_a["email"] = email
    resp_a = _post_register(client, payload_a)
    assert resp_a.status_code == 201

    before_count = len(_intake_rows(db_session))

    # 重复 email 注册应 409
    payload_b = _reg_payload(entry="founder")
    payload_b["email"] = email
    resp_b = _post_register(client, payload_b)
    assert resp_b.status_code == 409, resp_b.json

    after_count = len(_intake_rows(db_session))
    assert after_count == before_count, "失败的注册不应产生线索行"


def test_multiple_personal_entries_each_get_own_row(client, db_session, _open_reg_gate):
    """无 USCC 的个人入口：每条注册独立建行，互不合并。"""
    for _ in range(3):
        payload = _reg_payload(entry="partner")
        resp = _post_register(client, payload)
        assert resp.status_code == 201

    rows = _intake_rows(db_session)
    partner_rows = [r for r in rows if r.source == "registration" and r.uscc is None]
    assert len(partner_rows) >= 3
