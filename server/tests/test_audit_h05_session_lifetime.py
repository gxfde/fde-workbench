"""H-05（三仓审计 R1）：会话全局兜底——teardown_appcontext 统一关闭＋守卫。

审计判据（docs/audit/三仓基线审计-…-2026-12-03.md §〇 H-05 / §九）：
- ``sessionmaker`` 无 ``scoped_session``、无 ``teardown_appcontext``——683 处
  ``db.session()`` 仅 333 处 ``with`` 内，325 处赋值式靠人工 ``finally``；
- 修法（任务书 R1-6）：**不换 scoped_session、不改调用点**——``session()``
  创建即登记到 ``flask.g``，``teardown_appcontext`` 统一 ``close()``（重复
  close 是 no-op）；顺带显式池参数（DB-连接池同批）与 ``ai/overlays.py``
  自建会话所有权修复；
- 守卫：扫 ``= db.session()`` 且同函数既无 ``with`` 也无 ``close()`` ⇒ 失败
  （允许 ``# session-lifetime:`` 白名单注释——含义「由 H-05 全局兜底关闭」，
  先加白名单再开闸，本轮 40 处已全部注释化）。
"""
from __future__ import annotations

import ast
import os
from pathlib import Path

from flask import g
from sqlalchemy import text

from fde_api.ai.overlays import load_overlays
from fde_api.extensions import db

_SERVER_SRC = Path(__file__).resolve().parents[1] / "src" / "fde_api"


def _scan_violations() -> list[str]:
    """守卫扫描：函数内裸 ``= db.session()`` 且无 with/close/白名单 ⇒ 违规。"""
    violations: list[str] = []
    for root, dirs, files in os.walk(_SERVER_SRC):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fn in files:
            if not fn.endswith(".py"):
                continue
            path = Path(root) / fn
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                has_with = has_close = False
                assigns: list[int] = []
                for sub in ast.walk(node):
                    if isinstance(sub, ast.With):
                        for item in sub.items:
                            if "db.session()" in ast.unparse(item.context_expr):
                                has_with = True
                    if (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == "close"
                    ):
                        has_close = True
                    if isinstance(sub, ast.Assign) and "db.session()" in ast.unparse(
                        sub.value
                    ):
                        assigns.append(sub.lineno)
                if not assigns or has_with or has_close:
                    continue
                lines = src.splitlines()
                if any("# session-lifetime:" in lines[min(l, len(lines)) - 1] for l in assigns):
                    continue
                violations.append(f"{path.relative_to(_SERVER_SRC)}:{assigns[0]} in {node.name}")
    return violations


def test_no_undiciplined_db_session_assignments():
    """守卫钉：裸 ``= db.session()`` 必须带 close/with/白名单三者之一。"""
    violations = _scan_violations()
    assert violations == [], (
        "发现裸用 db.session()（无 with、无 close、无 session-lifetime 白名单）：\n"
        + "\n".join(violations)
        + "\n——请用 `with db.session() as s:`，或在函数内 close；"
        "确由 H-05 teardown 兜底的赋值式用法，在赋值行加 "
        "`# session-lifetime: H-05 teardown_appcontext 兜底统一关闭`。"
    )


def test_teardown_closes_tracked_sessions(app):
    """功能钉：db.session() 创建的会话经 teardown_appcontext 统一关闭。

    关闭断言用「连接归还池」（SQLAlchemy 2.x close() 后 is_active 仍为 True，
    不是可靠信号；checkedout 归零才是泄漏消除的真凭据）。
    """
    engine = app.extensions["fde_api_db"]
    with app.app_context():
        session = db.session()  # 走登记通道（工厂直取不经兜底，属绕过面）
        assert session in getattr(g, "_fde_sessions", [])
        session.execute(text("SELECT 1"))
        assert engine.pool.checkedout() >= 1
    # 上下文已退出 ⇒ 兜底已 close ⇒ 连接归还池
    assert engine.pool.checkedout() == 0


def test_double_close_is_noop(app):
    """with 用法与全局兜底零冲突：重复 close 是 no-op。"""
    engine = app.extensions["fde_api_db"]
    with app.app_context():
        factory = app.extensions["fde_api_session_factory"]
        with factory() as session:
            session.execute(text("SELECT 1"))
        # with 已关一次；teardown 再关一次不得报错（重复 close 是 no-op）
        session.close()
        assert engine.pool.checkedout() == 0


def test_request_connections_do_not_accumulate(client, app):
    """判据：请求往返后连接不随请求线性增长（1000 请求压测，池内复用）。"""
    engine = app.extensions["fde_api_db"]
    baseline = engine.pool.checkedout()
    for _ in range(1000):
        response = client.get("/api/v1/health/ready")
        assert response.status_code in (200, 503)
    # 每请求的会话经兜底关闭，连接全部归还池（不随请求线性增长）
    assert engine.pool.checkedout() == baseline == 0


def test_load_overlays_closes_its_own_session(app):
    """overlays 所有权修复：自建会话读完即关（审计确认的泄漏点 ai/overlays.py:213）。"""
    with app.app_context():
        engine = app.extensions["fde_api_db"]
        fragments, payload = load_overlays("simulation_workbench")
        assert fragments == [] and payload is None  # 空表软失败语义不变
        # 所有权修复的真凭据：自建会话已归还连接（is_active 在 close 后仍 True，
        # 见 test_teardown_closes_tracked_sessions 的语义注记）
        assert engine.pool.checkedout() == 0, "overlays 自建会话未关闭（泄漏复现）"
