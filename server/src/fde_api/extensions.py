from hashlib import sha256
from typing import Any

from flask import Flask, current_app, g, has_app_context, request
from redis import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from fde_api.config import Settings
from fde_api.storage import AliyunOssStorage, LocalObjectStorage, ObjectStorage


class Database:
    def init_app(self, app: Flask, settings: Settings) -> None:
        # H-05＋DB-连接池（三仓审计 R1）：池参数显式在位（缺省＝原默认 5+10/30s，
        # 行为零变化；部署面经 FDE_DB_POOL_SIZE 等键调）。SQLite 默认池不接受
        # pool_size/max_overflow/pool_timeout 与 PG options，故仅非 sqlite 传入。
        # statement_timeout 缺省不设（AI 长腿可达分钟级，盲目全局超时会打断长查询）。
        is_sqlite = settings.database_url.startswith("sqlite")
        engine_kwargs: dict[str, Any] = {
            "pool_pre_ping": True,
        }
        if not is_sqlite:
            engine_kwargs.update(
                {
                    "pool_size": settings.db_pool_size,
                    "max_overflow": settings.db_max_overflow,
                    "pool_timeout": settings.db_pool_timeout,
                }
            )
            if settings.db_statement_timeout_ms is not None:
                engine_kwargs["connect_args"] = {
                    "options": f"-c statement_timeout={settings.db_statement_timeout_ms}"
                }
        engine = create_engine(settings.database_url, **engine_kwargs)
        app.extensions["fde_api_db"] = engine
        app.extensions["fde_api_session_factory"] = sessionmaker(
            bind=engine,
            expire_on_commit=False,
        )
        # H-05（三仓审计 R1）：全局会话兜底——``session()`` 创建的会话登记到
        # ``flask.g``（``_fde_sessions``），应用上下文退出时统一 close。
        # 覆盖两类既有泄漏形态：赋值式漏 ``close()``（325 处靠人工 finally）与
        # ``with`` 之外的长持连接。重复 close 是 no-op（SQLAlchemy 语义），
        # 与 333 处既有 ``with db.session()`` 用法零冲突；不换 scoped_session
        # （会改 683 处调用语义，任务书 R1-6 明确不动）。
        app.teardown_appcontext(self._teardown_sessions)

    @staticmethod
    def _teardown_sessions(_error: BaseException | None = None) -> None:
        tracked = g.pop("_fde_sessions", None) or []
        for session in tracked:
            session.close()

    @property
    def engine(self) -> Engine:
        return current_app.extensions["fde_api_db"]

    def session(self) -> Session:
        session_factory: sessionmaker[Session] = current_app.extensions[
            "fde_api_session_factory"
        ]
        session = session_factory()
        if has_app_context():
            tracked: list[Session] | None = getattr(g, "_fde_sessions", None)
            if tracked is None:
                tracked = []
                g._fde_sessions = tracked  # type: ignore[attr-defined]
            tracked.append(session)
        return session

    def ping(self) -> bool:
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True


class RedisClient:
    def init_app(self, app: Flask, settings: Settings) -> None:
        app.extensions["fde_api_redis"] = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )

    def connection(self) -> Redis:
        """当前 app 上下文里的 Redis 客户端。"""
        return current_app.extensions["fde_api_redis"]

    def ping(self) -> bool:
        client: Redis = current_app.extensions["fde_api_redis"]
        return bool(client.ping())


class ObjectStorageExtension:
    _extension_key = "fde_api_object_storage"

    def init_app(self, app: Flask, settings: Settings) -> None:
        if settings.storage_backend == "local":
            storage: ObjectStorage = LocalObjectStorage(
                settings.local_storage_root,
                base_url_provider=lambda: request.host_url.rstrip("/"),
                signing_key=sha256(
                    f"fde-local-storage:{settings.jwt_secret}".encode()
                ).digest(),
            )
        else:
            storage = AliyunOssStorage(
                endpoint=settings.oss_endpoint,
                bucket_name=settings.oss_bucket or "",
                access_key_id=settings.oss_access_key_id,
                access_key_secret=settings.oss_access_key_secret,
            )
        app.extensions[self._extension_key] = storage

    @property
    def current(self) -> ObjectStorage:
        return current_app.extensions[self._extension_key]


db = Database()
redis_client = RedisClient()
object_storage = ObjectStorageExtension()
