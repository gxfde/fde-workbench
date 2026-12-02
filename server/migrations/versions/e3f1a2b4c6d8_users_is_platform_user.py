"""F2（2026-12-02，Vault fde-146）：users.is_platform_user —— 平台身份显式标记。

此前「平台身份 = org_id IS NULL」单一推断，自助注册用户（org_id=NULL）自动成为跨 org
平台身份。本迁移加显式布尔列，server_default=true 即**存量行全部视为平台身份**
（M1 拍板「存量用户不回填」⇒ 存量回归面零变化）；注册面自此分配独立 org 并置 false。
additive-only；downgrade 删列。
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
    op.drop_column("users", "is_platform_user")
