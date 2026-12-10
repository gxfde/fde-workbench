"""漏斗-3 P1：``lead_intakes`` 线索受理层（表单→池）机械钉。

口径权威＝docs/commercialization/线索受理与USCC去重口径-决策记录-重建版
-2026-12-05.md；三处待确认点 2026-12-10 蔡工「按推荐」拍板（P1 运营手动
导入 CLI 先行／运营呈现先 CLI 后桌面页／只做 USCC 去重、掩码 9111****XY）。
测试 USCC 为过 mod-31 校验位的合成值（非真实主体）。
"""
import json
import uuid
from dataclasses import dataclass

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from fde_api.auth.models import User
from fde_api.auth.passwords import hash_password
from fde_api.auth.tokens import issue_access_token
from fde_api.leads.models import LeadIntake
from fde_api.leads.service import mask_uscc

INITIAL_PASSWORD = "InitialPass!234"

#: 过 mod-31 校验位的合成 USCC（同 quota_service 字符集/权重现算验证）。
VALID_USCC = "91330106MA2B4XXY9U"


@dataclass(frozen=True)
class AuthorizedClient:
    client: object
    user: User
    headers: dict[str, str]

    def get(self, *args, **kwargs):
        return self.client.get(*args, headers=self.headers, **kwargs)


@pytest.fixture
def authorized_client_factory(client, db_session, settings):
    def create(role: str) -> AuthorizedClient:
        user = User(
            username=f"{role}.{uuid4_hex()}",
            display_name=role,
            role=role,
            password_hash=hash_password(INITIAL_PASSWORD),
            must_change_password=False,
            is_active=True,
        )
        db_session.add(user)
        db_session.commit()
        return AuthorizedClient(
            client, user, {"Authorization": f"Bearer {issue_access_token(user, settings)}"}
        )

    return create


def uuid4_hex() -> str:
    return uuid.uuid4().hex[:12]


@pytest.fixture
def admin_client(authorized_client_factory):
    return authorized_client_factory("admin")


@pytest.fixture
def viewer_client(authorized_client_factory):
    return authorized_client_factory("viewer")


def _write_jsonl(tmp_path, lines: list[dict]) -> str:
    path = tmp_path / "contact-form-export.jsonl"
    path.write_text(
        "\n".join(json.dumps(line, ensure_ascii=False) for line in lines) + "\n",
        encoding="utf-8",
    )
    return str(path)


def _import(app, tmp_path, lines: list[dict]):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["leads-import-contact-form", _write_jsonl(tmp_path, lines)])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def _intake_rows(db_session) -> list[LeadIntake]:
    return list(db_session.scalars(select(LeadIntake).order_by(LeadIntake.created_at)))


# ── 掩码口径 ────────────────────────────────────────────────────────


def test_mask_uscc_format():
    """掩码口径＝前 4 + **** + 后 2（9111****XY，OWNER 2026-12-10 拍板）。"""
    assert mask_uscc(VALID_USCC) == "9133****9U"
    assert mask_uscc(None) is None
    assert mask_uscc("") is None
    assert mask_uscc("abc") == "****"


# ── CLI 批导入 ──────────────────────────────────────────────────────


def test_cli_import_creates_rows_with_whitelist_projection(app, tmp_path, db_session):
    summary = _import(
        app,
        tmp_path,
        [
            {
                "contact": "13800000000",
                "consent": True,
                "uscc": VALID_USCC,
                "name": "蔡测试",
                "region": "杭州",
                "message": "想了解补贴",
                # 映射外键：不落库（白名单投影）
                "ip": "1.2.3.4",
                "utm_source": "spam",
            },
            {"contact": "wx: fallback-lead", "consent": True},
        ],
    )
    assert summary["received"] == 2
    assert summary["imported"] == 2
    assert summary["deduped"] == 0
    assert summary["errors"] == []

    rows = _intake_rows(db_session)
    assert len(rows) == 2
    with_uscc = next(row for row in rows if row.uscc is not None)
    assert with_uscc.source == "contact_form"
    assert with_uscc.status == "new"
    assert with_uscc.contact_channel == "13800000000"
    assert with_uscc.contact_name == "蔡测试"
    assert with_uscc.submit_count == 1
    # 白名单投影：允许键在场，映射外键零落库
    assert with_uscc.payload_json["contact"] == "13800000000"
    assert with_uscc.payload_json["region"] == "杭州"
    assert "ip" not in with_uscc.payload_json
    assert "utm_source" not in with_uscc.payload_json
    # 无 USCC 行每条一行
    without = next(row for row in rows if row.uscc is None)
    assert without.contact_channel == "wx: fallback-lead"


def test_cli_import_dedupes_same_uscc_onto_first_row(app, tmp_path, db_session):
    """同 USCC 重复提交不新开行：原行计数递增、联系面取最新提交。"""
    _import(
        app,
        tmp_path,
        [
            {"contact": "old-number", "consent": True, "uscc": VALID_USCC, "name": "旧名"},
            {"contact": "new-number", "consent": True, "uscc": VALID_USCC.lower()},
        ],
    )
    rows = _intake_rows(db_session)
    assert len(rows) == 1
    row = rows[0]
    assert row.submit_count == 2
    assert row.uscc == VALID_USCC  # 规范化大写落库
    assert row.contact_channel == "new-number"  # 最新触点
    assert row.contact_name == "旧名"  # 最新提交未带 name ⇒ 保留旧值


def test_uscc_partial_unique_backstop(db_session):
    """DB 兜底并发：同 USCC 第二行直接被部分唯一索引拒绝。"""
    db_session.add(
        LeadIntake(source="contact_form", status="new", uscc=VALID_USCC, contact_channel="a")
    )
    db_session.flush()
    db_session.add(
        LeadIntake(source="contact_form", status="new", uscc=VALID_USCC, contact_channel="b")
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_cli_line_errors_do_not_block_valid_lines(app, tmp_path, db_session):
    """行级错误不阻断整批：坏 USCC／缺 consent 逐行报错，合法行照常导入。"""
    summary = _import(
        app,
        tmp_path,
        [
            {"contact": "13800000000", "consent": True},
            {"contact": "13800000001", "consent": True, "uscc": "BAD-USCC"},
            {"contact": "13800000002", "consent": False},
            {"contact": "", "consent": True},
            "not-a-json-object",
        ],
    )
    assert summary["imported"] == 1
    codes = [error["code"] for error in summary["errors"]]
    assert codes == ["invalid_uscc", "consent_required", "invalid_contact", "invalid_line"]
    lines = [error["line"] for error in summary["errors"]]
    assert lines == [2, 3, 4, 5]
    assert len(_intake_rows(db_session)) == 1


# ── 状态机 ──────────────────────────────────────────────────────────


def _add_intake(db_session, **overrides) -> LeadIntake:
    params: dict = {"source": "contact_form", "status": "new", "contact_channel": "x"}
    params.update(overrides)
    row = LeadIntake(**params)
    db_session.add(row)
    db_session.commit()
    return row


def _set_status(app, intake_id: str, status: str, *extra: str):
    runner = app.test_cli_runner()
    return runner.invoke(args=["leads-set-status", intake_id, status, *extra])


def test_status_machine_happy_path_and_terminal_states(app, db_session):
    row = _add_intake(db_session)
    pooled = _set_status(app, row.id, "pooled")
    assert pooled.exit_code == 0, pooled.output
    converted = _set_status(
        app,
        row.id,
        "converted",
        "--converted-type",
        "project",
        "--converted-id",
        "proj-123",
    )
    assert converted.exit_code == 0, converted.output
    payload = json.loads(converted.output)
    assert payload["status"] == "converted"
    assert payload["converted_type"] == "project"
    assert payload["converted_id"] == "proj-123"

    # 终态不出边
    assert _set_status(app, row.id, "pooled").exit_code != 0
    assert "invalid_status_transition" in _set_status(app, row.id, "pooled").output


def test_status_machine_rejects_shortcuts_and_missing_conversion_pointers(app, db_session):
    row = _add_intake(db_session)
    # new → converted 不在合法流转闭集
    out = _set_status(
        app, row.id, "converted", "--converted-type", "project", "--converted-id", "p1"
    )
    assert out.exit_code != 0
    assert "invalid_status_transition" in out.output

    pooled = _set_status(app, row.id, "pooled")
    assert pooled.exit_code == 0
    # converted 缺指针位 ⇒ invalid_request
    missing = _set_status(app, row.id, "converted")
    assert missing.exit_code != 0
    assert "invalid_request" in missing.output


# ── 只读端点 ────────────────────────────────────────────────────────


def test_list_intakes_requires_admin(client, admin_client, viewer_client, db_session):
    assert client.get("/api/v1/leads/intakes").status_code == 401
    viewer = viewer_client.get("/api/v1/leads/intakes")
    assert viewer.status_code == 403
    assert viewer.json["error"]["code"] == "forbidden"
    admin = admin_client.get("/api/v1/leads/intakes")
    assert admin.status_code == 200
    assert admin.json["error"] is None


def test_list_intakes_masks_uscc_never_emits_plaintext(admin_client, db_session):
    _add_intake(db_session, uscc=VALID_USCC)
    response = admin_client.get("/api/v1/leads/intakes")
    assert response.status_code == 200
    body = json.dumps(response.json, ensure_ascii=False)
    assert VALID_USCC not in body  # 18 位明文零命中
    item = response.json["data"]["items"][0]
    assert item["uscc_masked"] == "9133****9U"
    assert "uscc" not in item  # 明文键不存在于投影


def test_list_intakes_filters_and_validates_params(admin_client, db_session):
    _add_intake(db_session, uscc=VALID_USCC, status="pooled")
    _add_intake(db_session)
    pooled_only = admin_client.get("/api/v1/leads/intakes?status=pooled")
    assert pooled_only.json["data"]["total"] == 1
    assert pooled_only.json["data"]["items"][0]["status"] == "pooled"
    bad_source = admin_client.get("/api/v1/leads/intakes?source=wechat")
    assert bad_source.status_code == 400
    assert bad_source.json["error"]["code"] == "invalid_source"
    bad_status = admin_client.get("/api/v1/leads/intakes?status=archived")
    assert bad_status.json["error"]["code"] == "invalid_status"


# ── 结构纪律 ────────────────────────────────────────────────────────


def test_no_foreign_key_to_projects():
    """线索 ≠ 项目：受理层**零外键指向 projects**（metadata 扫描钉死）。"""
    table = LeadIntake.__table__
    project_refs = [
        fk.target_fullname for fk in table.foreign_keys if "projects" in fk.target_fullname
    ]
    assert project_refs == []


def test_source_and_status_check_closures(db_session):
    """CHECK 闭集：越集 source/status 落库即红。"""
    db_session.add(LeadIntake(source="wechat", status="new", contact_channel="x"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
    db_session.add(LeadIntake(source="contact_form", status="archived", contact_channel="x"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
