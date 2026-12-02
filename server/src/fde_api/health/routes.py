from flask import Blueprint, jsonify

from fde_api.errors import error_response
from fde_api.extensions import db, redis_client


health_blueprint = Blueprint("health", __name__, url_prefix="/api/v1/health")


def database_ping() -> bool:
    try:
        return db.ping()
    except Exception:
        return False


def redis_ping() -> bool:
    try:
        return redis_client.ping()
    except Exception:
        return False


@health_blueprint.get("/live")
def live():
    return jsonify({"data": {"status": "ok"}, "error": None})


@health_blueprint.get("/ready")
def ready():
    # v0.2 (PG 迁移)：实现已是方言无关的 db.ping()，文案同步改为「数据库」。
    # v0.3 (2026-12-02, F5b)：函数名由 mysql_ping 正名为 database_ping——
    # 本仓自 v0.2 起已是 PG-only，MySQL 命名属历史遗留，继续保留会误导读者。
    db_status = "ok" if database_ping() else "unavailable"
    redis_status = "ok" if redis_ping() else "degraded"
    data = {"database": db_status, "redis": redis_status}

    if db_status != "ok":
        return error_response("service_unavailable", "Database is unavailable.", 503)

    return jsonify({"data": data, "error": None})
