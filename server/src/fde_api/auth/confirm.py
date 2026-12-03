"""单次显式授权密码确认（高风险写人工确认的共享原语）。

H-01（三仓审计 R1，2026-12-03 拍板②「记账人 ≠ 项目负责人 ＋ 密码」）：
回款额写入口的自余量双闸自此经本原语做二次密码确认。commercial/ 等域的
既有内联实现本轮**不迁移**（任务书 R1-1 明确不动，防止面状回归）；新增
高风险写消费方一律走本原语，不再新增第九/十处复制。

限流复用 ``auth/confirm_throttle``（CR-047：同 key、同阈值、同窗口）——
密码确认不做限流等于给爆破开新口，因此本原语是唯一入口而非可选封装。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from fde_api.auth.confirm_throttle import (
    TOO_MANY_ATTEMPTS_CODE,
    TOO_MANY_ATTEMPTS_MESSAGE,
    confirm_attempts_blocked,
    record_confirm_failure,
)
from fde_api.auth.models import User
from fde_api.auth.passwords import verify_password


class PasswordConfirmError(Exception):
    """密码确认失败（缺参/限流/错码）；code/message/status 与各域服务错误同构。"""

    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def require_password_confirm(session: Session, actor: User, password: object) -> None:
    """校验 actor 当前账号密码；失败计一次限流计数（5 次/15 分钟，CR-047）。"""
    if not isinstance(password, str) or not password:
        raise PasswordConfirmError(
            "invalid_request", "confirm_password 必填（高风险写人工确认）。", 400
        )
    if confirm_attempts_blocked(actor.id):
        raise PasswordConfirmError(
            TOO_MANY_ATTEMPTS_CODE, TOO_MANY_ATTEMPTS_MESSAGE, 429
        )
    current = session.get(User, actor.id)
    if current is None or not verify_password(current.password_hash, password):
        record_confirm_failure(actor.id)
        raise PasswordConfirmError("invalid_password", "当前账号密码不正确。", 403)
