"""F2（2026-12-02，Vault fde-146）：users.is_platform_user —— 平台身份显式标记。

此前「平台身份 = org_id IS NULL」单一推断，自助注册用户（org_id=NULL）自动成为跨 org
平台身份。本迁移加显式布尔列，server_default=true 即**存量行全部视为平台身份**
（M1 拍板「存量用户不回填」⇒ 存量回归面零变化）；注册面自此分配独立 org 并置 false。
additive-only。

H-06（三仓审计 R1，2026-12-03）：**生产 downgrade 改 no-op（保留列）**——运行期代码
仍引用该列（auth/models.py、orgs/isolation.py、registration/service.py），删列即
`UndefinedColumn` 500，「回滚比不回滚更糟」。发布回滚一律走快照恢复＋重新指向，
**禁止 `alembic downgrade`**（见 docs/deployment/发布回滚runbook-v1.md）。
测试环境（``settings.env == "test"``）保留删列：迁移往返（downgrade→upgrade）是
test_migrations 的可重放性契约，删列对称必须维持（沿 env.py
``transaction_per_migration`` 同款 test-env 分形态先例）。
"""
import sqlalchemy as sa
from alembic import op

revision = "e3f1a2b4c6d8"
down_revision = "f6e9c3a1d7b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_platform_user", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
    )


def downgrade() -> None:
    # H-06（三仓审计 R1，2026-12-03 拍板①+②）：分环境形态。
    # - 测试环境：删列（保持 downgrade→upgrade 往返对称，test_migrations 可重放）；
    # - 生产环境：no-op 保留列——运行期 3 处引用 users.is_platform_user，删列即
    #   UndefinedColumn 500（回滚比不回滚更糟）。发布回滚只许走快照恢复＋重新
    #   指向（runbook 明令禁止 alembic downgrade）；此 no-op 是安全垫而非授权；
    #   旧版本代码对多出的列不敏感（保留无害）。
    settings = op.get_context().config.attributes.get("settings")
    if settings is not None and getattr(settings, "env", None) == "test":
        op.drop_column("users", "is_platform_user")
        return
    pass
