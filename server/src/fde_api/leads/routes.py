"""线索受理层只读端点（漏斗-3 P1）：运营一张表看每条线索到哪一步。

纪律：

- **admin-only**（运营＝平台管理员；呈现「先 CLI 后桌面页」，OWNER
  2026-12-10 拍板——本端点是 CLI 之外的程序化读面，桌面运营页后批再挂）。
- **只读 GET**——受理层零外发、零状态变更外露（状态流转走运营 CLI，
  P1 不开公网写面；官网表单接入仍是运营手动导入，零新公网面）。
- **USCC 只出掩码**——``serialize_intake`` 是唯一投影点（``uscc_masked``），
  18 位明文不出服务端（机械钉：响应体明文零命中）。
- 人工管理面**不进 api_catalog**（沿 ops/todos 先例）。
"""
from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from fde_api.auth.decorators import require_auth
from fde_api.errors import error_response
from fde_api.extensions import db
from fde_api.leads.models import LEAD_INTAKE_SOURCES, LEAD_INTAKE_STATUSES
from fde_api.leads.service import list_intakes, serialize_intake

leads_blueprint = Blueprint("leads", __name__, url_prefix="/api/v1/leads")

DEFAULT_LIMIT = 100
MAX_LIMIT = 500


@leads_blueprint.get("/intakes")
@require_auth
def list_lead_intakes_route():
    if g.current_user.role != "admin":
        return error_response("forbidden", "线索受理层仅平台管理员可读。", 403)
    args = request.args
    source = args.get("source")
    if source is not None and source not in LEAD_INTAKE_SOURCES:
        return error_response(
            "invalid_source", "source 只接受 " + "/".join(LEAD_INTAKE_SOURCES) + "。", 400
        )
    status = args.get("status")
    if status is not None and status not in LEAD_INTAKE_STATUSES:
        return error_response(
            "invalid_status", "status 只接受 " + "/".join(LEAD_INTAKE_STATUSES) + "。", 400
        )
    limit = DEFAULT_LIMIT
    limit_raw = args.get("limit")
    if limit_raw is not None:
        try:
            limit = int(limit_raw)
        except ValueError:
            return error_response("invalid_request", "limit 必须是整数。", 400)
        if not 1 <= limit <= MAX_LIMIT:
            return error_response("invalid_request", f"limit 须在 1..{MAX_LIMIT}。", 400)
    # H-05 会话纪律：with 形态（用毕即还池），不落裸赋值。
    with db.session() as session:
        rows = list_intakes(session, source=source, status=status, limit=limit)
        items = [serialize_intake(row) for row in rows]
    return jsonify({"data": {"items": items, "total": len(items)}, "error": None})
