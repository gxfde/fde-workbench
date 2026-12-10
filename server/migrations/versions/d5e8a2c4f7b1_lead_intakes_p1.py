"""线索受理层 ``lead_intakes`` 表（漏斗-3 P1，2026-12-10 拍板「按推荐」）。

三路同收的独立受理层（不合并大表——线索 ≠ 项目，零外键指向 ``projects``）：
P1 落表＋``contact_form`` 运营手动导入 CLI；P2 注册→池、P3 认领→项目随各自
批次接线（``registration_user_id``／``diag_claim_id``／``dedupe_of_id`` 为
预置指针位，本批不写）。USCC 去重只做受理层标记：部分唯一 ``(uscc) WHERE
uscc IS NOT NULL`` 兜底并发——同键重复提交不新开行、原行 ``submit_count``
递增（服务层合并）；**额度闸不在此复制**（一主体一份免费额度在认领面
quota_service）。converted_type/converted_id 是裸指针（P3 回写，不建 FK）。
存量查重前置：生产库该表为本迁移新建（零存量行，无回填风险）。纯增量；
downgrade 直接 drop。
"""
import sqlalchemy as sa
from alembic import op

revision = "d5e8a2c4f7b1"
down_revision = "a7c9e1f3b5d7"
branch_labels = None
depends_on = None


def _timestamp_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "lead_intakes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        # 代号可空（P1 表单可能只有联系方式；对外呈现面用代号不用真名）
        sa.Column("subject_key", sa.String(length=64), nullable=True),
        # 去重键（规范化大写 USCC；无 USCC 线索不去重——OWNER 2026-12-10 拍板）
        sa.Column("uscc", sa.String(length=18), nullable=True),
        # 同 USCC 跨来源重复提交指向原行（P2/P3 接线位，本批不写）
        sa.Column("dedupe_of_id", sa.String(length=36), nullable=True),
        # 联系最小面（不落来源 IP、不落明文敏感扫描件面）
        sa.Column("contact_name", sa.String(length=100), nullable=True),
        sa.Column("contact_channel", sa.String(length=200), nullable=True),
        sa.Column("registration_user_id", sa.String(length=36), nullable=True),
        sa.Column("diag_claim_id", sa.String(length=36), nullable=True),
        # 转化指针（P3 回写；裸指针不建 FK——指向谁由转化动作决定）
        sa.Column("converted_type", sa.String(length=16), nullable=True),
        sa.Column("converted_id", sa.String(length=64), nullable=True),
        sa.Column("submit_count", sa.Integer(), nullable=False),
        sa.Column("last_submitted_at", sa.DateTime(timezone=True), nullable=True),
        # 来源原始载荷白名单投影（服务层按允许名单收敛，多余键不落库）
        sa.Column("payload_json", sa.JSON(), nullable=True),
        sa.Column("ops_note", sa.Text(), nullable=True),
        *_timestamp_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["dedupe_of_id"],
            ["lead_intakes.id"],
            name="fk_lead_intakes_dedupe_of",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["registration_user_id"],
            ["users.id"],
            name="fk_lead_intakes_registration_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["diag_claim_id"],
            ["lead_diagnostic_claims.id"],
            name="fk_lead_intakes_diag_claim",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "source IN ('contact_form', 'registration', 'diag_claim')",
            name="ck_lead_intakes_source",
        ),
        sa.CheckConstraint(
            "status IN ('new', 'pooled', 'converted', 'rejected')",
            name="ck_lead_intakes_status",
        ),
        sa.CheckConstraint(
            "converted_type IS NULL OR converted_type IN ('project', 'opportunity')",
            name="ck_lead_intakes_converted_type",
        ),
        sa.CheckConstraint(
            "uscc IS NULL OR char_length(uscc) = 18",
            name="ck_lead_intakes_uscc_len",
        ),
        sa.CheckConstraint("submit_count >= 1", name="ck_lead_intakes_submit_count"),
    )
    # USCC 去重键：同键只许一行（服务层合并计数，DB 兜底并发）
    op.create_index(
        "uq_lead_intakes_uscc",
        "lead_intakes",
        ["uscc"],
        unique=True,
        postgresql_where=sa.text("uscc IS NOT NULL"),
    )
    op.create_index(
        "ix_lead_intakes_status_created",
        "lead_intakes",
        ["status", "created_at"],
    )
    op.create_index("ix_lead_intakes_source", "lead_intakes", ["source"])


def downgrade() -> None:
    op.drop_index("ix_lead_intakes_source", table_name="lead_intakes")
    op.drop_index("ix_lead_intakes_status_created", table_name="lead_intakes")
    op.drop_index("uq_lead_intakes_uscc", table_name="lead_intakes")
    op.drop_table("lead_intakes")
