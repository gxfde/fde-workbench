"""F2（Vault fde-146）：平台身份显式标记 + 非 NULL-org 非平台身份 fail-closed。"""
from fde_api.auth.models import User
from fde_api.orgs.isolation import (
    is_platform_identity,
    org_scope_allows,
    org_scope_org_ids,
)
from fde_api.orgs.models import INTERNAL_ORG_ID
from fde_api.registration.service import _create_personal_org


def _user(**overrides) -> User:
    fields = dict(username="u", display_name="u", role="viewer", password_hash="!")
    fields.update(overrides)
    return User(**fields)


def test_default_flag_preserves_legacy_platform_semantics(db_session):
    """存量语义零变化：列默认 true ⇒ org_id=NULL 的存量用户仍是平台身份。"""
    legacy = _user(username="legacy.platform", org_id=None)
    db_session.add(legacy)
    db_session.flush()  # 列默认在 INSERT 时生效（与迁移 server_default=true 同口径）
    assert legacy.is_platform_user is True
    assert is_platform_identity(legacy) is True
    assert org_scope_org_ids(legacy) is None  # 不限


def test_explicit_false_revokes_platform_identity_even_with_null_org():
    """注册者：is_platform_user=False + org_id=None ⇒ 非平台身份，且作用域 fail-closed。"""
    user = _user(org_id=None, is_platform_user=False)
    assert is_platform_identity(user) is False
    assert org_scope_org_ids(user) == []  # 不是 None（不限）
    assert org_scope_allows(user, None) is True  # 平台级行
    assert org_scope_allows(user, INTERNAL_ORG_ID) is True  # 内部桶
    assert org_scope_allows(user, "some-other-org") is False  # 其它企业 org 一律拒


def test_org_membership_wins_over_flag():
    """有 org 归属即企业身份，即便标记仍为 true。"""
    user = _user(org_id="org-a", is_platform_user=True)
    assert is_platform_identity(user) is False
    assert org_scope_org_ids(user) == ["org-a", INTERNAL_ORG_ID]


def test_admin_is_platform_regardless(db_session):
    assert is_platform_identity(_user(role="admin", org_id=None, is_platform_user=False)) is True


def test_personal_org_is_created_per_registration(db_session):
    """个人主体一人一 org：enterprise 类型、无主体键、名含用户名、标记「本人自建」。"""
    org = _create_personal_org(db_session, "alice", "u-alice")
    db_session.flush()
    assert org.id is not None
    assert org.org_type == "enterprise"
    assert org.subject_key is None
    assert "alice" in org.name
    # 「本人自建」标记：受邀加入他人企业 org 时靠它把空壳个人 org 与企业账号区分开
    assert org.created_by_user_id == "u-alice"
