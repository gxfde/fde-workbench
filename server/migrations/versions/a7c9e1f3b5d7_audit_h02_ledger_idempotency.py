"""H-02＋★DB-约束洞（三仓审计 R1，2026-12-03）：台账幂等/冲正＋两处部分唯一。

三仓基线审计 §〇 H-02：收入台账无幂等键、无冲正路径——``reconciled``/``voided``
是死枚举，``CHECK (amount >= 0)`` 使错账只能再加正数「抵消」，科目账永久不平。
本迁移（1 个 revision，配套服务层 ``ledger_service.void_revenue_entry``）：

1. ``commercial_revenue_ledger``：
   - 部分唯一 ``(payment_id, line_item) WHERE payment_id IS NOT NULL``——幂等键，
     同一收款×同一名目只许一行（服务层 409 ``duplicate_ledger_entry``，DB 兜底并发）；
   - 新列 ``reversal_of_id``（self-FK, nullable）＋索引——冲正表达：``amount >= 0``
     不动，原行 ``voided``（退出合计）＋冲正行同额正数指回原行；
   - 新列 ``voided_by_user_id``/``voided_at``/``void_reason``——作废留「谁/何时/原因」。
2. ``lead_diagnostic_claims``：部分唯一 ``(session_id) WHERE status='pending'``——
   并发双 pending 兜底（claim_service 读-判-写窗口，服务层转 409 claim_in_flight）。
3. ``project_research_subjects``：全量唯一 ``(project_id, subject_key)`` 改部分唯一
   ``WHERE status='active'``——归档/合并让位行不再占键，同键可重新立项。

存量查重（2026-12-03 活库只读，任务书 R1-2 前置）：三条查重全零
（台账 0 行／claims 0 行／subjects 19 行无归档重复）——直接建约束无回填风险。
additive＋一处约束替换；downgrade 逆向还原。
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c9e1f3b5d7"
down_revision = "e3f1a2b4c6d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1) commercial_revenue_ledger：幂等键＋冲正/作废列 ──
    op.create_index(
        "uq_commercial_revenue_ledger_payment_line",
        "commercial_revenue_ledger",
        ["payment_id", "line_item"],
        unique=True,
        postgresql_where=sa.text("payment_id IS NOT NULL"),
    )
    op.add_column(
        "commercial_revenue_ledger",
        sa.Column(
            "reversal_of_id",
            sa.String(length=36),
            sa.ForeignKey(
                "commercial_revenue_ledger.id",
                name="fk_commercial_revenue_ledger_reversal_of",
                ondelete="RESTRICT",
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "commercial_revenue_ledger",
        sa.Column(
            "voided_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", name="fk_commercial_revenue_ledger_voided_by", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column(
        "commercial_revenue_ledger",
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "commercial_revenue_ledger",
        sa.Column("void_reason", sa.String(length=500), nullable=True),
    )
    op.create_index(
        "ix_commercial_revenue_ledger_reversal_of",
        "commercial_revenue_ledger",
        ["reversal_of_id"],
    )

    # ── 2) lead_diagnostic_claims：pending 部分唯一 ──
    op.create_index(
        "uq_lead_diagnostic_claims_session_pending",
        "lead_diagnostic_claims",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    # ── 3) project_research_subjects：全量唯一 → active 部分唯一 ──
    op.drop_constraint(
        "uq_project_research_subjects_project_key",
        "project_research_subjects",
        type_="unique",
    )
    op.create_index(
        "uq_project_research_subjects_project_key_active",
        "project_research_subjects",
        ["project_id", "subject_key"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_project_research_subjects_project_key_active",
        table_name="project_research_subjects",
    )
    op.create_unique_constraint(
        "uq_project_research_subjects_project_key",
        "project_research_subjects",
        ["project_id", "subject_key"],
    )
    op.drop_index(
        "uq_lead_diagnostic_claims_session_pending",
        table_name="lead_diagnostic_claims",
    )
    op.drop_index(
        "ix_commercial_revenue_ledger_reversal_of",
        table_name="commercial_revenue_ledger",
    )
    op.drop_column("commercial_revenue_ledger", "void_reason")
    op.drop_column("commercial_revenue_ledger", "voided_at")
    op.drop_column("commercial_revenue_ledger", "voided_by_user_id")
    op.drop_column("commercial_revenue_ledger", "reversal_of_id")
    op.drop_index(
        "uq_commercial_revenue_ledger_payment_line",
        table_name="commercial_revenue_ledger",
    )
