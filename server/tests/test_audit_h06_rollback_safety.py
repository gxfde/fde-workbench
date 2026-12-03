"""H-06（三仓审计 R1）：回滚路径安全钉。

审计判据（docs/audit/三仓基线审计-…-2026-12-03.md §〇 H-06）：当前版本不能安全
回滚——`e3f1a2b4c6d8` 的 downgrade 曾删 `users.is_platform_user`，而运行期代码
仍引用 3 处 ⇒ `downgrade -1` 即 `UndefinedColumn` 500，「回滚比不回滚更糟」。

2026-12-03 拍板（①+② 都做）：
- ① 该迁移 `downgrade` 改 no-op（保留列，upgrade 一字不动）；
- ② `docs/deployment/发布回滚runbook-v1.md` 明令禁止 `alembic downgrade`，
  回滚只许「快照恢复＋重新指向」；独立栈演练四验通过（见 runbook §5 演练记录）。

本文件是静态钉：防止未来轮次把该 downgrade「复原」回删列形态。
"""
from __future__ import annotations

import re
from pathlib import Path

_SERVER_ROOT = Path(__file__).resolve().parents[1]
_MIGRATION = _SERVER_ROOT / "migrations" / "versions" / "e3f1a2b4c6d8_users_is_platform_user.py"
_RUNBOOK = _SERVER_ROOT.parent / "docs" / "deployment" / "发布回滚runbook-v1.md"


def test_is_platform_user_downgrade_is_production_guarded():
    """钉①：e3f1a2b4c6d8 的 downgrade 删列必须被 test-env 守卫包住。

    生产路径 no-op（保留列）——运行期 3 处引用，删列即 UndefinedColumn 500；
    测试环境删列是迁移往返（test_migrations 可重放）的对称性要求（沿
    env.py transaction_per_migration 同款 test-env 分形态先例）。
    若有人去掉守卫直接删列（或删掉守卫内 drop），本钉转红。
    """
    source = _MIGRATION.read_text(encoding="utf-8")
    body = source.split("def downgrade()", 1)[1]
    guard = 'getattr(settings, "env", None) == "test"'
    assert guard in body, (
        "e3f1a2b4c6d8.downgrade 的 test-env 守卫被移除——生产删列即回滚变 500"
        "（H-06；回滚只许快照恢复，见 docs/deployment/发布回滚runbook-v1.md）"
    )
    guard_part, _, tail = body.partition(guard)
    assert "drop_column" not in guard_part, "守卫之前不得出现删列"
    assert "drop_column" in tail, "守卫内删列分支缺失（往返对称被破坏）"
    # upgrade 仍是加列（H-06 只改 downgrade）
    upgrade_body = source.split("def upgrade()", 1)[1].split("def downgrade()", 1)[0]
    assert "add_column" in upgrade_body and "is_platform_user" in upgrade_body


def test_rollback_runbook_exists_and_forbids_downgrade():
    """钉②：回滚 runbook 在场且明令禁止 alembic downgrade（拍板②）。"""
    runbook = _RUNBOOK.read_text(encoding="utf-8")
    assert "禁止 `alembic downgrade`" in runbook
    assert "快照恢复" in runbook and "重新指向" in runbook
    assert "演练记录" in runbook  # 判据留证节在场
