import itertools
import json
import os
import re
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from flask.testing import FlaskClient
from sqlalchemy import create_engine, delete, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from fde_api.app import create_app
from fde_api.config import Settings
from fde_api.extensions import db


SERVER_ROOT = Path(__file__).resolve().parents[1]

_ALLOWED_TEST_DATABASE_NAMES = {"fde_workbench_test"}

# 测试初始口令单点：曾散落在 14 个测试文件里重复定义同一字面量，持续制造
# secret 扫描噪声（评审会跟进清单 P3-7）。合成值，改口令只改这里。
INITIAL_PASSWORD = "InitialPass!234"


def seed_seat_fee_ledger_row(
    session,
    user_id: str,
    *,
    amount="3980.00",
    occurred_at=None,
    package_code: str = "bootcamp_practical",
    line_item: str = "software_subscription",
    status: str = "recorded",
):
    """测试种子：给用户落一行 ``seat_fee`` 科目行（H-03 席位开通互校）。

    H-03（三仓审计 R1）起 ``activate_seat`` 要求存在未作废 seat_fee 台账行；
    本助手只服务于测试夹具（fake 数据、不触真实计费——§17-1 六道闸不变）。
    ``occurred_at`` 可显式传过去时刻（判期用例造 13 个月前的旧行）。
    """
    from datetime import datetime, timezone
    from decimal import Decimal

    from fde_api.commercial.models import CommercialRevenueLedger

    row = CommercialRevenueLedger(
        subject_type="seat_fee",
        line_item=line_item,
        status=status,
        amount=Decimal(str(amount)),
        subject_user_id=user_id,
        package_code=package_code,
        source_uri="fdeops://test-seed/seat_fee",
        content_hash="a" * 64,
        recorded_by_user_id=user_id,
        occurred_at=occurred_at or datetime.now(timezone.utc),
    )
    session.add(row)
    session.flush()
    return row
_FORBIDDEN_DATABASE_NAMES = {
    "fde_workbench",
    "twenty",
    "postgres",
    "template0",
    "template1",
}


# ── 限流键的测试隔离：每个用例一个独立来源 IP ──
# 登录限流与注册面节流的计数都按**来源 IP** 落在共享 Redis（测试库）上——
# 若所有用例共用 127.0.0.1，前一个用例留下的计数会把后一个用例挡在限流上
# （用例之间互相牵连，典型症状：某个用例忽然 429）。
# 按 app 实例（＝用例）分配独立来源 IP，等价于「每台来源主机独立计数」，
# 生产语义不变（限流键始终是来源 IP）。显式传 environ_base 的用例
# （限流专项用例）自带 IP，不受此件影响。
_IP_SEQ = itertools.count(1)


def _worker_octet() -> int:
    """xdist worker 编号（gw0..gw3）→ IP 的一段，避免并行 worker 之间撞键。"""
    worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
    digits = "".join(ch for ch in worker if ch.isdigit())
    return int(digits) % 254 if digits else 0


class PerTestIPClient(FlaskClient):
    """每个客户端实例一个固定来源 IP 的测试客户端。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        seq = next(_IP_SEQ)
        self._source_ip = (
            f"203.{(seq // 254) % 254}.{_worker_octet()}.{(seq % 254) + 1}"
        )

    def open(self, *args, **kwargs):
        environ_base = dict(kwargs.pop("environ_base", None) or {})
        environ_base.setdefault("REMOTE_ADDR", self._source_ip)
        return super().open(*args, environ_base=environ_base, **kwargs)



def _read_local_env_file() -> dict[str, str]:
    """读仓根 .env 的键值对。

    认三个键：``FDE_DB_PASSWORD``（口令）、``FDE_TEST_DATABASE_URL``（整条
    URL，显式指定优先）、``FDE_TEST_DATABASE_NAME``（只给库名，口令仍走
    .env——worktree 用它把自己钉在专属测试库上，见 D14）。
    """
    values: dict[str, str] = {}
    env_path = SERVER_ROOT.parent / ".env"
    if not env_path.exists():
        return values
    for line in env_path.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator:
            values[key.strip()] = value.strip()
    return values


def resolve_test_database_url() -> str:
    """Resolve the dedicated PostgreSQL test database URL.

    Safety contract (goal prompt §0.6): tests must never fall back to the
    development/production FDE_DATABASE_URL, and the resolved database name
    must be an allowed test database before any migration (downgrade) runs.

    现地治理（D14）：解析优先级 = 进程环境 FDE_TEST_DATABASE_URL
    > 仓根 .env 的 FDE_TEST_DATABASE_URL > 仓根 .env 的 FDE_TEST_DATABASE_NAME
    + FDE_DB_PASSWORD 合成 > 默认共享库 fde_workbench_test。
    每个 worktree 用 .env 把自己钉在专属库上（库名仍
    必须以 _test 结尾）——其他会话的外来戳“外来戳”
    不再能抹掉本会话的 schema（见 05 清单 §0 第 2 步记录）。
    """
    url = os.environ.get("FDE_TEST_DATABASE_URL", "").strip()
    local = _read_local_env_file()
    if not url:
        url = local.get("FDE_TEST_DATABASE_URL", "").strip()
    if not url:
        password = local.get("FDE_DB_PASSWORD", "")
        if password:
            database = local.get("FDE_TEST_DATABASE_NAME", "").strip()
            database = database or "fde_workbench_test"
            url = (
                "postgresql+psycopg://fde:"
                + quote_plus(password)
                + "@127.0.0.1:15432/"
                + database
            )
    if not url:
        raise RuntimeError(
            "FDE_TEST_DATABASE_URL is required: point it at a dedicated "
            "PostgreSQL test database, e.g. "
            "postgresql+psycopg://fde:<password>@127.0.0.1:15432/fde_workbench_test"
        )
    parsed = make_url(url)
    if parsed.drivername != "postgresql+psycopg":
        raise RuntimeError(
            "Refusing to run tests with driver "
            f"{parsed.drivername!r}: only postgresql+psycopg is supported"
        )
    database_name = parsed.database or ""
    if (
        database_name in _FORBIDDEN_DATABASE_NAMES
        or database_name not in _ALLOWED_TEST_DATABASE_NAMES
        and not database_name.endswith("_test")
    ):
        raise RuntimeError(
            "Refusing to run tests against database "
            f"{database_name!r}: a dedicated *_test database is required"
        )
    # 安全契约的另一半：远端机器上的 *_test 同样可能承载真实数据，而测试
    # 会迁移/清表/降级——只允许指向本机回环地址。
    host = (parsed.host or "").lower()
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError(
            "Refusing to run tests against host "
            f"{host!r}: only loopback test databases are allowed"
        )
    return url


# ---------------------------------------------------------------------------
# xdist 每 worker 隔离（架构评估 P1-3：把 1 小时量级的反馈环压到分钟量级）
#
# 为什么必须每个 worker 独占一块（两条独立的互踩面）：
#   ① 每用例的 DELETE-all 清库：并发 worker 在同一份数据上会互删对方的数据；
#   ② 会话级 advisory lock（_SESSION_LOCK_KEY）：PG 的 advisory lock 以
#      **database** 为域，同库多 worker 会把整场测试重新串行化——那正是本项
#      要消除的等待。
#
# 两条隔离路径（按可用权限择一，**都不回落共享 public**）：
#   A. 每 worker 一个独立**库**（fde_workbench_w{N}_test）：需要 CREATEDB；
#      CI 的 postgres:16 容器里 POSTGRES_USER=fde 即超级用户，天然具备。
#   B. 每 worker 一个独立 **schema**（fde_xdist_w{N}，同一库不同 schema）：
#      本机开发库常常没有建库权限时走这条——search_path 隔离 + advisory lock
#      键按 worker 分化，等价隔离。
#
# A 路径的库名保持 *_test 结尾 ⇒ 上面那道「只允许测试库」硬闸一字不改（红线不动）。
# 派生方式：xdist 给每个 worker 进程注入 PYTEST_XDIST_WORKER=gwN。
# ---------------------------------------------------------------------------

_XDIST_WORKER_ENV = "PYTEST_XDIST_WORKER"
_XDIST_DB_PREFIX = "fde_workbench_w"
_XDIST_DB_SUFFIX = "_test"
_XDIST_SCHEMA_PREFIX = "fde_xdist_w"


def _xdist_worker_index() -> int | None:
    """当前进程是第几个 xdist worker；非 xdist 运行返回 None。"""
    worker = os.environ.get(_XDIST_WORKER_ENV, "").strip()
    if not worker:
        return None
    match = re.fullmatch(r"gw(\d+)", worker)
    if match is None:
        return None
    return int(match.group(1))


def _database_exists(maintenance_url: str, name: str) -> bool:
    with create_engine(maintenance_url).connect() as conn:
        row = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}
        ).first()
    return row is not None


def _try_create_worker_database(base_url: str, name: str) -> bool:
    """尝试建 worker 专用测试库；成功返回 True，无建库权限返回 False。

    **绝不静默回落到共享库**：共享库下并发 worker 会互删数据、清库与
    advisory lock 互相踩踏，那不是「慢一点」，是「不可信的绿」。
    """
    parsed = make_url(base_url)
    maintenance = parsed.set(database="postgres").render_as_string(hide_password=False)
    try:
        engine = create_engine(maintenance, isolation_level="AUTOCOMMIT")
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}
            ).first()
            if exists is None:
                conn.execute(text(f'CREATE DATABASE "{name}"'))
        engine.dispose()
        return True
    except Exception:  # noqa: BLE001 —— 无建库权限或并发竞态都落到 B 路径
        # 并发建库竞态：另一个 worker 刚建好 → 再查一次，存在即视为成功。
        try:
            return _database_exists(maintenance, name)
        except Exception:  # noqa: BLE001 —— 连查都失败就是真的没权限
            return False


def _ensure_worker_schema(base_url: str, schema: str) -> str:
    """B 路径：建 worker 专用 schema，并把 URL 指向它（search_path）。

    search_path 只含 worker schema（**不含 public**）：宁可「relation does not
    exist」当场炸，也不静默回落到 public 的同名表（那正是跨 worker 串数据的
    形态）。迁移文件里无任何 `public.` 限定、无 CREATE EXTENSION、无显式
    schema=——DDL 会整体落在 worker schema 内（PG 的 DDL 用 search_path 首位）。
    """
    engine = create_engine(base_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
    engine.dispose()
    url = make_url(base_url)
    return url.update_query_dict({"options": f"-c search_path={schema}"}).render_as_string(
        hide_password=False
    )


def _resolve_worker_database_url(base_url: str) -> str:
    """xdist worker → 隔离 URL；非 xdist 运行原样返回。"""
    index = _xdist_worker_index()
    if index is None:
        return base_url
    db_name = f"{_XDIST_DB_PREFIX}{index}{_XDIST_DB_SUFFIX}"
    if _try_create_worker_database(base_url, db_name):
        return make_url(base_url).set(database=db_name).render_as_string(hide_password=False)
    # B 路径：同一库、不同 schema（并按 schema 分化 advisory lock 键）
    return _ensure_worker_schema(base_url, f"{_XDIST_SCHEMA_PREFIX}{index}")


def _worker_schema_from_url(database_url: str) -> str | None:
    """从 URL 里读回 worker schema（B 路径）；A 路径或单进程返回 None。"""
    raw_options = make_url(database_url).query.get("options", "")
    options = raw_options if isinstance(raw_options, str) else ""
    match = re.search(r"search_path=([A-Za-z0-9_]+)", options)
    return match.group(1) if match else None


@pytest.fixture(scope="session")
def test_settings(tmp_path_factory):
    return Settings(
        env="test",
        database_url=_resolve_worker_database_url(resolve_test_database_url()),
        redis_url=os.environ.get("FDE_TEST_REDIS_URL", "redis://127.0.0.1:16379/2"),
        jwt_secret="test-secret-with-at-least-thirty-two-characters",
        local_storage_root=tmp_path_factory.mktemp("fde-object-storage"),
        # 封闭测试面：Settings 默认经 env_file=".env" 暗读 server/.env（活体部署配置）。
        # 本地活体一旦启用 FDE_AGENT_HOST_CHANNEL_ENABLED 等部署键，agent 路由面测试集体假红
        # （2026-11-22 R3 轮实录）。测试设置必须与 CI 同语义——CI 上没有 server/.env。
        _env_file=None,
    )


@pytest.fixture
def settings(test_settings, tmp_path):
    return test_settings.model_copy(
        update={"local_storage_root": tmp_path / "object-storage"}
    )


@pytest.fixture
def alembic_config(test_settings):
    config = Config(str(SERVER_ROOT / "alembic.ini"))
    config.attributes["settings"] = test_settings
    return config


@pytest.fixture
def engine(test_settings):
    database_engine = create_engine(test_settings.database_url)
    try:
        yield database_engine
    finally:
        database_engine.dispose()


_SESSION_LOCK_KEY = "fde_workbench_test_session"


def _session_lock_key(database_url: str) -> str:
    """会话级 advisory lock 的键。

    PG 的 advisory lock 以 **database** 为域：A 路径（每 worker 一个库）下
    各 worker 各锁各的，天然隔离；B 路径（同一库、不同 schema）下库相同 ⇒
    必须让锁键也按 worker 分化，否则并发 worker 仍被这一把锁重新串行化
    （那正是本项要消除的等待）。单进程运行沿用原键，不改变既有行为。
    """
    schema = _worker_schema_from_url(database_url)
    return _SESSION_LOCK_KEY if schema is None else f"{_SESSION_LOCK_KEY}_{schema}"


@pytest.fixture(scope="session", autouse=True)
def migrated_test_schema(test_settings):
    assert test_settings.env == "test"
    assert make_url(test_settings.database_url).database.endswith("_test")
    # 会话级 PG advisory lock：本机/CI 上若有两个 pytest 进程同时指向同一
    # 测试库（运行器重复派发、并行任务），迁移 downgrade/upgrade 与每用例
    # 清理会互相踩踏（死锁/表消失的假失败）。持锁串行化整个测试会话。
    # xdist 并行时按 worker 分化（B 路径），并行 worker 之间不再互相等待。
    lock_key = _session_lock_key(test_settings.database_url)
    worker_schema = _worker_schema_from_url(test_settings.database_url)
    lock_engine = create_engine(test_settings.database_url)
    lock_conn = lock_engine.connect()
    try:
        lock_conn.execute(text(f"SELECT pg_advisory_lock(hashtext('{lock_key}'))"))
    except Exception:
        lock_conn.close()
        lock_engine.dispose()
        raise
    try:
        config = Config(str(SERVER_ROOT / "alembic.ini"))
        config.attributes["settings"] = test_settings
        _reconcile_test_schema(config, lock_conn, schema=worker_schema)
        # 项目建行的 projects.sop_phase 外键指向 sop_nodes.node_key，生产环境由
        # load_seeds.py 灌入 SOP 快照；测试库迁移后同样灌入，保证同一行为。
        seed_reference_data(test_settings.database_url)
        yield
    finally:
        # 保险带：中途任何语句留下 aborted 事务都不该让解锁本身炸掉
        # （解锁是持锁清理的唯一出口；干净事务上 rollback 是无害空操作）。
        lock_conn.rollback()
        lock_conn.execute(text(f"SELECT pg_advisory_unlock(hashtext('{lock_key}'))"))
        lock_conn.close()
        lock_engine.dispose()


def _current_alembic_stamp(conn) -> str | None:
    """当前测试库 alembic_version 戳（无表=空 schema→None=base）。"""
    try:
        row = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
        return str(row[0]) if row else None
    except Exception:  # noqa: BLE001 - 表未建（空 schema）即 base
        # 探测失败已把当前事务打进 aborted 态，必须回滚——否则会话末
        # pg_advisory_unlock 撞 InFailedSqlTransaction（CI 全新库必踩，
        # goal-c8 CR-002 首版回归）。会话级 advisory 锁不随事务回滚释放。
        conn.rollback()
        return None


def _known_alembic_revisions(config) -> set[str]:
    """本树迁移链全部 revision（从磁盘迁移文件解析 `revision = "..."` / `revision: str = '...'`）。

    外来戳判定基准=本树 `migrations/versions/` 里实际存在的 revision 集合。
    直接解析文件（不依赖 alembic ScriptDirectory 内部 API——`versions`/
    `iterate_revisions` 在不同 alembic 版有差异）：任一被其它 worktree 盖成
    本树没有的 revision 的戳即判为外来。兼容两种声明形态：
      revision = "d4e6f8a2c7b9"          （无注解）
      revision: str = 'b4e8c1a7d2f6'     （带类型注解，单引号）
    """
    versions_dir = SERVER_ROOT / "migrations" / "versions"
    known: set[str] = set()
    for path in versions_dir.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        # 匹配 `revision` 声明行，兼容：
        #   revision = "d4e6f8a2c7b9"            （无注解）
        #   revision: str = 'b4e8c1a7d2f6'       （带类型注解，单引号）
        # `[:=]` 吃到 `:` 或 `=`，随后可选注解类型名（`str`）+ 分隔 `=`，再取引号内 id。
        for match in re.findall(r'^revision(?::\s*\w+)?\s*=\s*["\']([a-f0-9]+)["\']', text, flags=re.MULTILINE):
            known.add(match)
    return known


def _reconcile_test_schema(config, lock_conn, *, schema: str | None = None) -> None:
    """迁移到 head；对外来迁移链戳自愈（goal-c CR-002 根治）。

    共享测试库可能被另一个 worktree 会话盖成**本树迁移链之外**的 revision
    （其未提交/已合并但本地树滞后时）。此时 `downgrade base` 报
    "Can't locate revision" 使全部 DB 用例 setup 即 E。检测法：读当前戳，若不在
    本树 `script.versions`（含多 head 各支）内→重建 schema 再 `upgrade head`
    （alembic_version 一并删除）；base（无戳/空戳）直接 upgrade；
    链内任意已落戳照旧 `downgrade base`→`upgrade head`（roundtrip 干净）。

    ``schema`` 非空 = xdist 的 B 路径（同一库分 schema）：外来戳时只重建
    worker 自己那块 schema——重建 public 会连坐掉别的 worker 与并发会话的数据。
    """
    stamp = _current_alembic_stamp(lock_conn)
    if not stamp:  # 空 schema 或 base：无外来戳，直接升级到 head
        command.upgrade(config, "head")
        return
    if stamp in _known_alembic_revisions(config):
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        return
    # 外来戳（本树无此 revision）：重建 schema 再升级，避开 "Can't locate revision"。
    if schema is None:
        lock_conn.execute(text("DROP SCHEMA public CASCADE"))
        lock_conn.execute(text("CREATE SCHEMA public"))
    else:
        lock_conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        lock_conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    lock_conn.commit()
    command.upgrade(config, "head")


def seed_reference_data(database_url: str) -> None:
    """迁移到 head 后灌 sop_nodes / module_catalog 引用种子（A1：种子是投影）。

    独立成函数：test_migrations 的 roundtrip 用例 downgrade→upgrade(head)
    会把这两张表重建为空，每个 roundtrip 回到 head 后都必须重灌，否则
    后续所有建项目的测试撞 fk_projects_sop_phase_sop_nodes。
    """
    if str(SERVER_ROOT) not in sys.path:
        sys.path.insert(0, str(SERVER_ROOT))
    from load_seeds import _upsert_module_catalog, _upsert_sop_nodes

    engine = create_engine(database_url)
    try:
        with Session(engine) as session, session.begin():
            _upsert_sop_nodes(session)
            _upsert_module_catalog(session)
    finally:
        engine.dispose()


class _FakeRedis:
    """M5-WP4④⑤（P1 批准）：进程内最小 incr/expire/ttl/delete 语义。

    测试默认隔离 Redis——共享 Redis 16379 的 ``auth:register:{ip}`` 日限
    计数跨进程跨轮累加（PerTestIPClient 每进程从头编号 → 低序 IP 撞日限
    → fail-closed 429 污染全量，commercial 域三连挂实证）。app fixture
    显式覆盖 extensions；真 Redis 行为的集成钉在各自专测自装配（同款
    test_auth_rate_limit/test_research_imports 先例），不受默认覆盖影响。
    """

    def __init__(self) -> None:
        self.counters: dict[str, int] = {}
        self.ttls: dict[str, int] = {}
        self.strings: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}

    def incr(self, key: str) -> int:
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    def expire(self, key: str, seconds: int) -> bool:
        self.ttls[key] = seconds
        return True

    def ttl(self, key: str) -> int:
        return self.ttls.get(key, 86400)

    def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            found = False
            for space in (self.counters, self.strings, self.lists):
                if space.pop(key, None) is not None:
                    found = True
            if found:
                removed += 1
        return removed

    def scan_iter(self, match: str | None = None) -> Iterator[str]:
        import fnmatch

        pattern = match or "*"
        for key in list(self.counters) + list(self.strings) + list(self.lists):
            if fnmatch.fnmatchcase(key, pattern):
                yield key

    def ping(self) -> bool:
        return True

    def setex(self, key: str, seconds: int, value: str) -> bool:
        self.strings[key] = value
        self.ttls[key] = seconds
        return True

    def rpush(self, key: str, *values: str) -> int:
        self.lists.setdefault(key, []).extend(values)
        return len(self.lists[key])

    def llen(self, key: str) -> int:
        return len(self.lists.get(key, []))

    def lpop(self, key: str, count: int | None = None):
        items = self.lists.get(key)
        if not items:
            return None
        if count is None:
            return items.pop(0)
        popped = items[:count]
        self.lists[key] = items[count:]
        return popped

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        items = self.lists.get(key, [])
        n = len(items)
        if start < 0:
            start = max(n + start, 0)
        if end < 0:
            end = n + end + 1
        else:
            end = min(end + 1, n)
        return items[start:max(end, start)] if end >= start else []

    def ltrim(self, key: str, start: int, end: int) -> bool:
        items = self.lrange(key, start, end)
        self.lists[key] = items
        return True

    def lock(self, name: str, timeout: int | None = None,
             blocking: bool = True) -> "_FakeRedisLock":
        return _FakeRedisLock()

    def get(self, key: str) -> str | None:
        # 真 Redis 语义：incr 计数键同样可 GET 读回（整数以字符串形态返回）
        if key in self.strings:
            return self.strings[key]
        if key in self.counters:
            return str(self.counters[key])
        return None

    def set(self, key: str, value: str, ex: int | None = None,
            nx: bool = False) -> bool | None:
        # NX 语义（research 预览锁）：键已存在 → 不覆盖，返回 None（真 Redis 同款）
        if nx and key in self.strings:
            return None
        self.strings[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True


class _FakeRedisLock:
    """进程内无争用锁（redis-py Lock 同形最小面）：acquire 恒真。"""

    def acquire(self, blocking: bool = True,
                blocking_timeout: float | None = None) -> bool:
        return True

    def release(self) -> None:
        return None

    def __enter__(self) -> "_FakeRedisLock":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


@pytest.fixture
def app(settings):
    app = create_app(settings)
    app.config.update(TESTING=True)
    # M5-WP4④⑤：测试默认进程内隔离 Redis（见 _FakeRedis docstring）。
    app.extensions["fde_api_redis"] = _FakeRedis()
    # 限流键含来源 IP——每个用例一个独立来源 IP（计数落在共享 Redis 上，
    # 共用回环地址会让用例互相牵连）。见 PerTestIPClient。
    app.test_client_class = PerTestIPClient
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db_session(app) -> Session:
    from fde_api.auth.models import RefreshSession, User
    from fde_api.documents.models import (
        DocumentGenerationJob,
        DocumentTemplate,
        DocumentTemplateVersion,
        ProjectDocument,
        ProjectDocumentDraft,
        ProjectDocumentVersion,
    )
    from fde_api.files.models import ProjectFile, ProjectFileVersion, UploadSession
    from fde_api.guidance.models import PresurveyIntake, ProjectGuidanceAnalysis, ProjectPresurveySource
    from fde_api.jobs.models import BackgroundJob, OutboxEvent
    # 多客户工作平台 M1：orgs 归属表。users/projects/operation_events.org_id
    # 均以 **RESTRICT** 引用 orgs（归属不级联删）⇒ 全表清空顺序＝先在
    # _clear_tables 顶部把三处 org_id 引用置 NULL 解除引用，再删 orgs 行；
    # orgs 自身经 created_by 引用 users（RESTRICT），故 orgs 必须先于 users
    # 删除（元组位置在 User 之前）。内部组织行清空后由 _clear_tables 尾部
    # 幂等重播（归属戳的 FK 兜底目标必须在每个用例都在场）。
    from fde_api.orgs.models import (
        INTERNAL_ORG_ID,
        INTERNAL_ORG_NAME,
        Org,
    )
    # 多客户 M5-1：组织成员邀请表（org_id RESTRICT 引用 orgs）⇒ 清理序先于 orgs。
    from fde_api.commercial.models import OrgMemberInvitation
    # 多客户工作平台 M2：注册生命周期行（user_id/reviewed_by 均 RESTRICT
    # 引用 users）——清理序必须先于 users。
    from fde_api.registration.models import UserRegistration
    from fde_api.mailing.models import MailingEvent, MailingSend
    from fde_api.control.models import (
        AIModelConfig,
        AIProviderConfig,
        AutomationApproval,
        AutomationTask,
        AutomationTaskRun,
        ChannelBinding,
        KnowledgeSnapshot,
        PluginChangeRequest,
        PluginInstallation,
        PluginInstallationRevision,
        PluginCatalogSync,
        PluginPackage,
        SkillDefinition,
        SkillVersion,
        UserAIAccessGrant,
    )
    from fde_api.research.models import (
        ProjectAIOpportunityProfile,
        ProjectResearchPersonalMemo,
        ProjectResearchAnswer,
        ProjectResearchForm,
        ProjectResearchExport,
        ProjectResearchFormRevision,
        ProjectResearchImportBatch,
        ProjectResearchSubject,
        ProjectResearchSubjectLink,
        TemplateResearchField,
        TemplateResearchForm,
        TemplateResearchSection,
    )
    from fde_api.workbench.models import (
        IndustryTemplate,
        IndustryTemplateVersion,
        ModuleCatalog,
        OperationEvent,
        Project,
        ProjectMember,
        ProjectModule,
        ProjectTask,
        ProjectTaskCollaborator,
        ProjectTaskDependency,
        TemplateModule,
        TemplateTask,
        TemplateTaskDependency,
    )
    # goal-d3：agent 表簇（artifacts/tool_calls 引用 runs，runs 被
    # project_solutions.agent_run_id 引用——清理序见 cleanup_models 注释）。
    from fde_api.agents.models import (
        AgentArtifact,
        AgentCredential,
        AgentRegistry,
        AgentRun,
        AgentToolCall,
        SolutionReviewCheckpoint,
    )

    cleanup_models = (
        __import__("fde_api.integrations.models", fromlist=["OntologyBindingUpgrade"]).OntologyBindingUpgrade,
        __import__("fde_api.integrations.models", fromlist=["ProjectOntologyBinding"]).ProjectOntologyBinding,
        # AF2-WP1：资料画像报告行。project_id/created_by 均 **FK RESTRICT**
        # ——必须先于 projects/users 清理（AF2 data_engineering 域）。
        __import__("fde_api.data_engineering.models", fromlist=["DataProfile"]).DataProfile,
        # AF2-WP3：隔离执行记录行。plan_id→transform_plans（**FK RESTRICT**）
        # ——必须先于 TransformPlan/projects/users 清理（AF2 data_engineering 域）。
        __import__("fde_api.data_engineering.models", fromlist=["TransformRun"]).TransformRun,
        # AF2-WP2：类型化转换计划行。同上 **FK RESTRICT** 双外键——先于
        # projects/users 清理（AF2 data_engineering 域）。
        __import__("fde_api.data_engineering.models", fromlist=["TransformPlan"]).TransformPlan,
        # AE1-WP2：回滚批次行。execution_id→action_executions（**FK RESTRICT**）
        # ——必须**先于** ActionExecution 清理（AE1 action_execution 域，子先父后）。
        __import__("fde_api.action_execution.models", fromlist=["ActionCompensation"]).ActionCompensation,
        # AE1-WP4：审计日志行。execution_id→action_executions（**FK RESTRICT**）
        # ——必须**先于** ActionExecution 清理（AE1 action_execution 域，子先父后）。
        __import__("fde_api.action_execution.models", fromlist=["ActionExecutionLog"]).ActionExecutionLog,
        # AE1-WP1：单步执行记录行。**零外键**（org/requester 按值存，契约
        # OrgId string；禁自造 tenant_id）——清理序无硬依赖，随域段落位。
        __import__("fde_api.action_execution.models", fromlist=["ActionExecution"]).ActionExecution,
        __import__("fde_api.system_configuration", fromlist=["SystemConfiguration"]).SystemConfiguration,
        # 获客诊断 T-15：渠道链接注册表。``created_by`` 指向 users（**FK
        # SET NULL**）；与线索行零外键（channel_ref 是字符串列）——先于
        # users 清理即可；**零外键指向 projects**。
        __import__(
            "fde_api.diagnostics.models", fromlist=["LeadDiagnosticChannelLink"]
        ).LeadDiagnosticChannelLink,
        # 漏斗-3 P1：线索受理层。``registration_user_id``/``diag_claim_id``/
        # ``dedupe_of_id`` 均 **FK RESTRICT**——必须先于 users 与诊断簇清理；
        # **零外键指向 projects**（线索 ≠ 项目，metadata 扫描钉死）。
        __import__("fde_api.leads.models", fromlist=["LeadIntake"]).LeadIntake,
        # 获客诊断 T-10a：匿名诊断会话行。唯一外键指向 users（claimed_by，
        # **FK SET NULL**）——必须先于 users 清理；**零外键指向 projects**
        # （线索 ≠ 项目，metadata 扫描钉死）。
        __import__(
            "fde_api.diagnostics.models", fromlist=["LeadDiagnosticSession"]
        ).LeadDiagnosticSession,
        # 商业化 G5：区域合作商四表。结算关联行引用伙伴/G3 科目行/项目，
        # 伙伴行引用 users（**FK RESTRICT**）——必须先于 G4 两表、科目层、
        # 派单簇与 users 清理；内部子先父后。
        __import__(
            "fde_api.commercial.models", fromlist=["RegionalServiceSettlement"]
        ).RegionalServiceSettlement,
        __import__(
            "fde_api.commercial.models", fromlist=["RegionalSaleGate"]
        ).RegionalSaleGate,
        __import__(
            "fde_api.commercial.models", fromlist=["RegionalPartner"]
        ).RegionalPartner,
        __import__(
            "fde_api.commercial.models", fromlist=["RegionalPartnerTier"]
        ).RegionalPartnerTier,
        # 商业化 G4：商机两表。商机行引用派单交付包、G3 科目层与 users
        # （**FK RESTRICT**）——必须先于派单簇、科目层与 users 清理。
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialOpportunity"]
        ).CommercialOpportunity,
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialOpportunityRule"]
        ).CommercialOpportunityRule,
        # 商业化 G3：收入科目层五表。科目行引用派单分账/交付包、报价/收款/合同、
        # 培训权益与分成配置（**FK RESTRICT**）——必须先于派单簇与 users 清理；
        # 内部子先父后：ledger（引 split_rules）→ split_rules。
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialRevenueLedger"]
        ).CommercialRevenueLedger,
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialCertificationRecord"]
        ).CommercialCertificationRecord,
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialDeductionElection"]
        ).CommercialDeductionElection,
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialFeeConfig"]
        ).CommercialFeeConfig,
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialSplitRule"]
        ).CommercialSplitRule,
        # 派单簇（goal-r2 起）：结算/offer 先于包（FK RESTRICT），包先于
        # project_solutions/projects/quotes；证据链与档案先于 users。
        # goal-r3：package_access 先于包（FK RESTRICT）。
        __import__("fde_api.dispatch.models", fromlist=["PackageAccess"]).PackageAccess,
        # goal-r6：disputes 引用包（FK RESTRICT），先于包清理。
        __import__("fde_api.dispatch.models", fromlist=["Dispute"]).Dispute,
        __import__("fde_api.dispatch.models", fromlist=["DispatchSettlementAllocation"]).DispatchSettlementAllocation,
        __import__("fde_api.dispatch.models", fromlist=["DeliverySettlement"]).DeliverySettlement,
        __import__("fde_api.dispatch.models", fromlist=["DispatchOffer"]).DispatchOffer,
        __import__("fde_api.dispatch.models", fromlist=["DeliveryPackage"]).DeliveryPackage,
        __import__("fde_api.dispatch.models", fromlist=["DispatchRuleVersion"]).DispatchRuleVersion,
        __import__("fde_api.dispatch.models", fromlist=["FdeLevelEvidence"]).FdeLevelEvidence,
        __import__("fde_api.dispatch.models", fromlist=["FdeProfile"]).FdeProfile,
        # goal-d5：纪要/话轮/会议（minutes→turns→meetings 子表先清；话轮
        # 引用 agent_registry RESTRICT，会议引用 projects/users RESTRICT）。
        __import__("fde_api.meetings.models", fromlist=["ReviewMeetingMinutes"]).ReviewMeetingMinutes,
        __import__("fde_api.meetings.models", fromlist=["ReviewMeetingTurn"]).ReviewMeetingTurn,
        __import__("fde_api.meetings.models", fromlist=["ReviewMeeting"]).ReviewMeeting,
        # goal-d7：O-3 额度台账（ref_id 为软引用，只挂 projects/users RESTRICT）
        __import__("fde_api.agents.models", fromlist=["SeatActionLedger"]).SeatActionLedger,
        # goal-d9：翻译器草稿（created_by 挂 users RESTRICT，先于 users 清）
        __import__("fde_api.translator.models", fromlist=["TranslatorTranslation"]).TranslatorTranslation,
        # T-B1 封包半（goal-tb tb4）：结项交付包两表（包引用 projects/users
        # RESTRICT；items CASCADE 随包）
        __import__("fde_api.handover.models", fromlist=["HandoverPackageItem"]).HandoverPackageItem,
        __import__("fde_api.handover.models", fromlist=["HandoverPackage"]).HandoverPackage,
        # T-A9（goal-tb tb1）：纪要/草稿（均引用 projects/users RESTRICT；
        # minutes.draft_id 为纯指针无 FK，两表同簇先后无约束依赖）
        __import__("fde_api.transcripts.models", fromlist=["InterviewMinutes"]).InterviewMinutes,
        __import__("fde_api.transcripts.models", fromlist=["TranscriptDraft"]).TranscriptDraft,
        # V3.1 P0-1：discovery 四表（sources→requirements→facts→extractions 子表先清；
        # 全部引用 projects/users RESTRICT，源行为软指针无 FK）
        __import__("fde_api.discovery.models", fromlist=["RequirementSource"]).RequirementSource,
        __import__("fde_api.discovery.models", fromlist=["Requirement"]).Requirement,
        __import__("fde_api.discovery.models", fromlist=["BusinessFact"]).BusinessFact,
        __import__("fde_api.discovery.models", fromlist=["DiscoveryExtraction"]).DiscoveryExtraction,
        # goal-d3：审核节点与产物引用 project_solutions（RESTRICT），先于方案；
        # tool_calls/artifacts 引用 runs，同样先清。
        __import__("fde_api.agents.models", fromlist=["SolutionReviewCheckpoint"]).SolutionReviewCheckpoint,
        __import__("fde_api.agents.models", fromlist=["AgentToolCall"]).AgentToolCall,
        __import__("fde_api.agents.models", fromlist=["AgentArtifact"]).AgentArtifact,
        __import__("fde_api.solutions.models", fromlist=["ProjectSolutionExport"]).ProjectSolutionExport,
        __import__("fde_api.solutions.models", fromlist=["ProjectSolutionOpportunity"]).ProjectSolutionOpportunity,
        __import__("fde_api.solutions.models", fromlist=["ProjectSolution"]).ProjectSolution,
        # goal-d3：runs 被 project_solutions.agent_run_id 引用（RESTRICT），先于
        # runs 清方案；registry 被 runs 引用，先清 runs。
        __import__("fde_api.agents.models", fromlist=["AgentRun"]).AgentRun,
        __import__("fde_api.agents.models", fromlist=["AgentCredential"]).AgentCredential,
        __import__("fde_api.agents.models", fromlist=["AgentRegistry"]).AgentRegistry,
        __import__("fde_api.control.chat", fromlist=["AIChatTurn"]).AIChatTurn,
        __import__("fde_api.control.chat", fromlist=["AIConversation"]).AIConversation,
        __import__("fde_api.control.lcsc_skills", fromlist=["LcscSkillRun"]).LcscSkillRun,
        __import__("fde_api.control.weixin_models", fromlist=["WeixinInbox"]).WeixinInbox,
        __import__("fde_api.control.weixin_models", fromlist=["WeixinAccount"]).WeixinAccount,
        __import__("fde_api.control.model_preferences", fromlist=["ModelPreference"]).ModelPreference,
        AIModelConfig,
        AIProviderConfig,
        PluginChangeRequest,
        PluginInstallationRevision,
        PluginInstallation,
        PluginCatalogSync,
        PluginPackage,
        SkillVersion,
        SkillDefinition,
        AutomationApproval,
        AutomationTaskRun,
        KnowledgeSnapshot,
        AutomationTask,
        ChannelBinding,
        UserAIAccessGrant,
        ProjectResearchExport,
        DocumentGenerationJob,
        ProjectDocumentVersion,
        ProjectDocumentDraft,
        ProjectDocument,
        DocumentTemplateVersion,
        DocumentTemplate,
        ProjectGuidanceAnalysis,
        ProjectPresurveySource,
        # goal-d1：录入卡引用 projects/users（RESTRICT），先于两表清理。
        PresurveyIntake,
        ProjectFileVersion,
        UploadSession,
        ProjectFile,
        OutboxEvent,
        BackgroundJob,
        MailingSend,
        MailingEvent,
        ProjectResearchAnswer,
        ProjectResearchImportBatch,
        ProjectResearchFormRevision,
        ProjectResearchForm,
        ProjectResearchSubjectLink,
        ProjectResearchPersonalMemo,
        ProjectAIOpportunityProfile,
        ProjectResearchSubject,
        TemplateResearchField,
        TemplateResearchSection,
        TemplateResearchForm,
        # V3 T-E1：一等证据引用 projects（CASCADE）/users（SET NULL），显式先清
        __import__("fde_api.evidence.models", fromlist=["ProjectEvidence"]).ProjectEvidence,
        # V3 T-O1：别名引用 terms（CASCADE），terms 引用 projects/users + 自引用
        # canonical（SET NULL），均先于 projects/users 清理
        __import__("fde_api.ontology.models", fromlist=["OntologyTermAlias"]).OntologyTermAlias,
        __import__("fde_api.ontology.models", fromlist=["OntologyTerm"]).OntologyTerm,
        # V3 T-O2：类型注册表引用 projects（CASCADE）/users（SET NULL），先于两表清理
        __import__(
            "fde_api.ontology.models", fromlist=["OntologyRelationType"]
        ).OntologyRelationType,
        # V3 T-O3：变更集引用 projects（CASCADE）/users（SET NULL），先于两表清理
        __import__(
            "fde_api.ontology.models", fromlist=["OntologyChangeSet"]
        ).OntologyChangeSet,
        # V3 T-W2：node_runs 引用 runs（CASCADE），runs 引用 definitions（RESTRICT，
        # 故必须先于 definitions 清理）与 projects/users
        __import__("fde_api.workflows.models", fromlist=["WorkflowNodeRun"]).WorkflowNodeRun,
        __import__("fde_api.workflows.models", fromlist=["WorkflowRun"]).WorkflowRun,
        # V3 T-W1：workflow 版本行引用 definitions（CASCADE），definitions 引用
        # projects/users（RESTRICT/SET NULL），均先于两表清理
        __import__("fde_api.workflows.models", fromlist=["WorkflowDefinitionVersion"]).WorkflowDefinitionVersion,
        __import__("fde_api.workflows.models", fromlist=["WorkflowDefinition"]).WorkflowDefinition,
        # V3.1 P0-3：交付方案三表（links→items→plans 子表先清；links 引用
        # project_tasks RESTRICT，必须先于 ProjectTask 清理）
        __import__("fde_api.plans.models", fromlist=["DeliveryPlanTaskLink"]).DeliveryPlanTaskLink,
        __import__("fde_api.plans.models", fromlist=["DeliveryPlanItem"]).DeliveryPlanItem,
        __import__("fde_api.plans.models", fromlist=["DeliveryPlan"]).DeliveryPlan,
        # V3.1 P1-2：测试计划三表（executions→cases→plans 子表先清；plans 引用
        # project_tasks RESTRICT，必须先于 ProjectTask 清理）
        __import__("fde_api.quality.models", fromlist=["TestExecution"]).TestExecution,
        __import__("fde_api.quality.models", fromlist=["TestCase"]).TestCase,
        __import__("fde_api.quality.models", fromlist=["TestPlan"]).TestPlan,
        # F 线 T4：兼任承载表（assigned_by_user_id RESTRICT 引用 users，先于 users 清理）
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialRoleAssignment"]
        ).CommercialRoleAssignment,
        # 商业化 G1：权益两表（均引用 users RESTRICT，先于 users 清理；
        # training 行与 entitlement 行互不引用，子表先清）
        __import__(
            "fde_api.commercial.models", fromlist=["TrainingEntitlement"]
        ).TrainingEntitlement,
        __import__(
            "fde_api.commercial.models", fromlist=["CommercialEntitlement"]
        ).CommercialEntitlement,
        # 商业化 G6：企业空间两表（triage/choice 引用 subjects 与 users RESTRICT，
        # 先于 G2 额度两表清理）
        __import__(
            "fde_api.commercial.models", fromlist=["EnterprisePaidOptionChoice"]
        ).EnterprisePaidOptionChoice,
        __import__(
            "fde_api.commercial.models", fromlist=["EnterpriseTriageDecision"]
        ).EnterpriseTriageDecision,
        # 商业化 G2：免费额度两表（quota 引用 subjects RESTRICT，子表先清）
        __import__(
            "fde_api.commercial.models", fromlist=["EnterpriseFreeQuota"]
        ).EnterpriseFreeQuota,
        __import__(
            "fde_api.commercial.models", fromlist=["EnterpriseQuotaSubject"]
        ).EnterpriseQuotaSubject,
        OperationEvent,
        ProjectTaskDependency,
        ProjectTaskCollaborator,
        ProjectTask,
        ProjectModule,
        ProjectMember,
        Project,
        TemplateTaskDependency,
        TemplateTask,
        TemplateModule,
        IndustryTemplateVersion,
        IndustryTemplate,
        ModuleCatalog,
        # 多客户 M5-1：组织成员邀请表（org_id RESTRICT 引用 orgs）⇒ 先于 orgs 清理
        OrgMemberInvitation,
        Org,
        # 多客户 M2：注册生命周期行（RESTRICT 引用 users，先于 users 清理）。
        UserRegistration,
        RefreshSession,
        User,
    )

    def _clear_tables(engine) -> None:
        with engine.begin() as connection:
            # 多客户 M1：orgs 三处引用先解除（RESTRICT——全表清空路径不能依赖
            # 逐行顺序），orgs 行本身在元组 Org 位删除；内部组织行随后重播。
            connection.execute(text("UPDATE users SET org_id = NULL"))
            connection.execute(text("UPDATE projects SET org_id = NULL"))
            connection.execute(text("UPDATE operation_events SET org_id = NULL"))
            connection.execute(
                text("UPDATE project_research_forms SET current_revision_id = NULL")
            )
            connection.execute(
                text("UPDATE project_research_form_revisions SET parent_revision_id = NULL")
            )
            connection.execute(
                text("UPDATE project_research_subjects SET parent_subject_id = NULL")
            )
            # V3 T-O4b：合并指向是同表自引用外键（RESTRICT），清理先解除再删行。
            connection.execute(
                text("UPDATE project_research_subjects SET merged_into_subject_id = NULL")
            )
            connection.execute(
                text("UPDATE project_files SET current_version_id = NULL")
            )
            connection.execute(
                text("UPDATE project_file_versions SET parent_version_id = NULL")
            )
            connection.execute(
                text("UPDATE project_file_versions SET preview_version_id = NULL")
            )
            connection.execute(
                text("UPDATE project_documents SET current_version_id = NULL")
            )
            connection.execute(
                text("UPDATE project_document_versions SET parent_version_id = NULL")
            )
            for model in cleanup_models:
                connection.execute(delete(model))
            # 多客户 M1：平台内部组织幂等重播（迁移在 schema 层播种，本夹具
            # 清空会带走它——归属戳的 RESTRICT 兜底目标必须对每个用例在场）。
            connection.execute(
                text(
                    "INSERT INTO orgs (id, org_type, name) "
                    "VALUES (:org_id, 'internal', :name) "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"org_id": INTERNAL_ORG_ID, "name": INTERNAL_ORG_NAME},
            )

            # F 线 T2：逐测清行会把迁移种入的「上线前初始基线」一并抹掉
            # （G4 ensure_rule / G5 ensure_tier_catalog 同款家族）。与迁移种子
            # 同源（fde_api.dispatch.baseline 常量）就地补建：每个用例起跑时
            # 基线在场＝生产形态；需要 §11.1 降级态的用例显式退役（见
            # test_dispatch_p1_r5.retire_active_rule_versions）。幂等
            # （ON CONFLICT），事件不在此补建——initial_baseline 痕迹是
            # 迁移时刻工件，由专项用例自行驱动。
            from fde_api.dispatch.baseline import (
                FIVE_SEAT_BASELINE_SNAPSHOT,
                FIVE_SEAT_BASELINE_VERSION_NO,
            )

            moment = datetime.now(timezone.utc)
            connection.execute(
                text(
                    "INSERT INTO dispatch_rule_versions"
                    " (id, version_no, status, rule_snapshot, published_at,"
                    "  effective_at, created_at, updated_at)"
                    " VALUES (:id, :version_no, 'active', CAST(:snapshot AS json),"
                    "         :moment, :moment, :moment, :moment)"
                    " ON CONFLICT (version_no) DO NOTHING"
                ),
                {
                    "id": str(uuid4()),
                    "version_no": FIVE_SEAT_BASELINE_VERSION_NO,
                    "snapshot": json.dumps(FIVE_SEAT_BASELINE_SNAPSHOT),
                    "moment": moment,
                },
            )

    with app.app_context():
        engine = db.engine
        _clear_tables(engine)
        session = db.session()
        try:
            yield session
        finally:
            session.rollback()
            session.close()
            _clear_tables(engine)
