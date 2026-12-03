"""★M-5.3（三仓审计 R1）：全局鉴权兜底守卫。

审计判据（docs/audit/三仓基线审计-…-2026-12-03.md §二 M-5.3）：``app.py`` 无
全局鉴权钩子，鉴权完全依赖每路由 ``@require_auth``——新路由漏装饰即公开。
修法（任务书 R6→R1 提前批）：装饰器打标记＋遍历 ``url_map`` 断言；
**故意漏装饰能转红**。

本文件三钉：
1. 真实 app 的 ``unauthenticated_endpoints`` 必须为空（漏装饰即 CI 红）；
2. 负例控制：合成 app 注入一条未标记路由 ⇒ 守卫必须抓到（守卫本身有效，
   不是恒绿）；
3. 白名单纪律：每条登记必须带非空理由（登记即评审点的机械化）。
"""
from __future__ import annotations

from flask import Flask, jsonify

from fde_api.auth.decorators import require_auth
from fde_api.auth.public_endpoints import (
    MARKER_ATTR,
    PUBLIC_ENDPOINTS,
    PUBLIC_PATH_PREFIXES,
    unauthenticated_endpoints,
)


def test_real_app_has_no_unauthenticated_leak(app):
    """钉①：漏装饰即红——新增路由不标记也不登记白名单，本例转红。"""
    leaked = unauthenticated_endpoints(app)
    assert leaked == [], (
        "发现未鉴权且未登记白名单的端点（M-5.3 全局鉴权兜底守卫）：\n"
        + "\n".join(leaked)
        + "\n——若确属公网面：到 auth/public_endpoints.py 登记并写明保护机制；"
        "否则补 @require_auth。"
    )


def test_guard_catches_deliberately_unmarked_route():
    """钉②：故意漏装饰能转红——合成 app 的裸路由被守卫抓到。"""
    probe = Flask(__name__)
    probe.config["SETTINGS"] = None

    @probe.get("/api/v1/oops/unmarked")
    def _unmarked():  # pragma: no cover - 只测守卫枚举，不发起请求
        return jsonify({})

    @probe.get("/api/v1/marked/ok")
    def _marked():  # pragma: no cover
        return jsonify({})

    # 手工模拟 require_auth 的标记行为（不走 JWT 解码）
    probe.view_functions["_marked"] = require_auth(probe.view_functions["_marked"])

    leaked = unauthenticated_endpoints(probe)
    assert "GET /api/v1/oops/unmarked" in leaked
    assert "GET /api/v1/marked/ok" not in leaked


def test_public_allowlist_entries_carry_reasons():
    """钉③：白名单每条必须带非空理由（登记即评审点的机械化）。"""
    for method, path, reason in PUBLIC_ENDPOINTS:
        assert reason.strip(), f"白名单缺理由：{method} {path}"
    for method, prefix, reason in PUBLIC_PATH_PREFIXES:
        assert reason.strip(), f"前缀白名单缺理由：{method} {prefix}"


def test_marker_attribute_is_set_by_require_auth():
    """require_auth 包裹后视图带标记（require_role 族经它包裹同享）。"""

    @require_auth
    def _view():  # pragma: no cover
        return jsonify({})

    assert getattr(_view, MARKER_ATTR, False) is True
