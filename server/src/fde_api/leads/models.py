"""线索受理层数据模型：``lead_intakes``（漏斗-3 P1，2026-12-10）。

**与项目的隔离**（承接诊断域同款结构纪律，metadata 扫描钉死）：

- **零外键指向 ``projects``**——线索 ≠ 项目。``converted_type``／
  ``converted_id`` 是**裸指针**（P3 立项转化时回写；指向谁由转化动作决定，
  不建 FK，转化前的历史不受项目生命周期影响）。
- **三路同收**：``source`` 闭集 ``contact_form|registration|diag_claim``，
  P1 只落 ``contact_form``（官网 /contact/ 表单的运营手动导入）；P2 注册→池、
  P3 认领→项目随各自批次接线。
- **USCC 去重只做受理层标记**：部分唯一索引兜底并发——同 USCC 重复提交
  不新开行，原行 ``submit_count`` 递增；**额度闸不在此复制**（一主体一份
  免费额度的闸在认领面 quota_service）。USCC 列存**规范化大写**明文（与
  commercial 域 subject_key 同规），**对外呈现一律掩码**（``9111****XY``）。
- **零外发**：受理层只写库、只被运营读；不发信、不变更外部状态。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from fde_api.auth.models import UTCDateTime
from fde_api.workbench.models import Base, TimestampMixin, new_uuid

#: 来源闭集（三路同收；P1 只接线 contact_form）。
LEAD_INTAKE_SOURCES = ("contact_form", "registration", "diag_claim")

#: 状态机闭集：new → pooled → converted / rejected（converted/rejected 终态）。
LEAD_INTAKE_STATUSES = ("new", "pooled", "converted", "rejected")

#: 转化指针闭集（P3 回写用；裸指针不建 FK）。
LEAD_INTAKE_CONVERTED_TYPES = ("project", "opportunity")


class LeadIntake(Base, TimestampMixin):
    """一行 = 一条受理层线索（同 USCC 重复提交合并到首行计数）。"""

    __tablename__ = "lead_intakes"
    __table_args__ = (
        CheckConstraint(
            "source IN ('contact_form', 'registration', 'diag_claim')",
            name="ck_lead_intakes_source",
        ),
        CheckConstraint(
            "status IN ('new', 'pooled', 'converted', 'rejected')",
            name="ck_lead_intakes_status",
        ),
        CheckConstraint(
            "converted_type IS NULL OR converted_type IN ('project', 'opportunity')",
            name="ck_lead_intakes_converted_type",
        ),
        # USCC 规范化 18 位（大写；导入面经 mod-31 校验后落库）
        CheckConstraint(
            "uscc IS NULL OR char_length(uscc) = 18",
            name="ck_lead_intakes_uscc_len",
        ),
        CheckConstraint("submit_count >= 1", name="ck_lead_intakes_submit_count"),
        # USCC 去重键：同键只许一行（服务层合并计数，DB 兜底并发）——
        # 无 USCC 的线索不去重（每条一行；联系方式去重本期不做，OWNER 拍板）。
        Index(
            "uq_lead_intakes_uscc",
            "uscc",
            unique=True,
            postgresql_where=text("uscc IS NOT NULL"),
        ),
        Index("ix_lead_intakes_status_created", "status", "created_at"),
        Index("ix_lead_intakes_source", "source"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="new")
    # 代号（可空——P1 表单可能只有联系方式；对外呈现面用代号不用真名）
    subject_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 去重键（规范化大写 USCC；可空——无 USCC 线索不去重）
    uscc: Mapped[str | None] = mapped_column(String(18), nullable=True)
    # 同 USCC 跨来源重复提交指向原行（P2/P3 接线用；P1 合并语义不写此列）
    dedupe_of_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("lead_intakes.id", name="fk_lead_intakes_dedupe_of", ondelete="RESTRICT"),
        nullable=True,
    )
    # 联系最小面（运营联系所需；不落来源 IP、不落明文敏感扫描件面）
    contact_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contact_channel: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # P2 接线位：注册行指针（可空 FK users）
    registration_user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", name="fk_lead_intakes_registration_user", ondelete="RESTRICT"),
        nullable=True,
    )
    # P3 接线位：诊断认领行指针（可空 FK lead_diagnostic_claims）
    diag_claim_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "lead_diagnostic_claims.id", name="fk_lead_intakes_diag_claim", ondelete="RESTRICT"
        ),
        nullable=True,
    )
    converted_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    converted_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 同 USCC 重复提交在原行计数（受理层标记；额度闸不在受理层复制）
    submit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # 来源原始载荷白名单投影（服务层按允许名单收敛，多余键不落库）
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # 运营受理备注（自由文本；不外发）
    ops_note: Mapped[str | None] = mapped_column(Text, nullable=True)
