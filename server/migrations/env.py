from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from fde_api import system_configuration  # noqa: F401
from fde_api.auth.models import Base
from fde_api.config import Settings
from fde_api.workbench import models as workbench_models  # noqa: F401
from fde_api.files import models as file_models  # noqa: F401
from fde_api.jobs import models as job_models  # noqa: F401
from fde_api.documents import models as document_models  # noqa: F401
from fde_api.solutions import models as solution_models  # noqa: F401
from fde_api.agents import models as agent_models  # noqa: F401  (goal-d3)
from fde_api.meetings import models as meeting_models  # noqa: F401  (goal-d5)
from fde_api.guidance import models as guidance_models  # noqa: F401
from fde_api.control import models as control_models  # noqa: F401
from fde_api.mailing import models as mailing_models  # noqa: F401
from fde_api.dispatch import models as dispatch_models  # noqa: F401
from fde_api.translator import models as translator_models  # noqa: F401  (goal-d9)
from fde_api.evidence import models as evidence_models  # noqa: F401  (V3 T-E1)
from fde_api.projects.gate_receipt import (  # noqa: F401  (V3.3 M5-WP2 D29 回执+契约)
    AcceptanceContract,
    GateEvaluationReceipt,
)
from fde_api.workflows import models as workflow_models  # noqa: F401  (V3 T-W1)
from fde_api.ontology import models as ontology_models  # noqa: F401  (V3 T-O1)
from fde_api.integrations import models as ontology_binding_models  # noqa: F401  (V3.3 M2 WP4)
from fde_api.data_engineering import models as data_engineering_models  # noqa: F401  (AF2-WP1)
from fde_api.action_execution import models as action_execution_models  # noqa: F401  (AE1-WP1)
from fde_api.solution_repo import models as solution_repo_models  # noqa: F401  (AF3-WP1)
from fde_api.transcripts import models as transcript_models  # noqa: F401  (T-A9)
from fde_api.handover import models as handover_models  # noqa: F401  (T-B1)
from fde_api.simulation import models as simulation_models  # noqa: F401  (V3.2 G2)
from fde_api.discovery import models as discovery_models  # noqa: F401  (V3.1 P0-1)
from fde_api.plans import models as plans_models  # noqa: F401  (V3.1 P0-3)
from fde_api.quality import models as quality_models  # noqa: F401  (V3.1 P1-2)
from fde_api.commercial import models as commercial_models  # noqa: F401  (商业化 G1)
from fde_api.diagnostics import models as diagnostics_models  # noqa: F401  (获客诊断 T-10a)
from fde_api.leads import models as lead_models  # noqa: F401  (漏斗-3 P1 线索受理层)
from fde_api.orgs import models as org_models  # noqa: F401  (多客户 M1)
from fde_api.registration import models as registration_models  # noqa: F401  (多客户 M2)
from fde_api.control import model_preferences, weixin_models, chat, lcsc_skills  # noqa: F401

config = context.config

if config.config_file_name is not None:
    # CR-041：fileConfig 默认 disable_existing_loggers=True —— 它会把「导入期创建的
    # 模块级 logger」（logging.getLogger(__name__)，如 workflows/executor.py）整体置
    # disabled=True，于是同一测试会话内 caplog 对这些 logger 永远空捕（此前只能
    # 逐测试显式解禁，属基建缺陷而非业务行为）。显式关闭该行为：只重配 alembic
    # 自身的 logger，不动已存在的模块级 logger。
    fileConfig(config.config_file_name, disable_existing_loggers=False)

settings = config.attributes.get("settings") or Settings()
target_metadata = Base.metadata


def render_custom_types(type_: str, obj: object, autogen_context) -> str | bool:
    """v0.2 (PG 迁移): 自定义类型在迁移文件里的渲染。

    autogenerate 默认把 UTCDateTime() 渲染成 fde_api.auth.models.UTCDateTime()，
    但不会生成对应 import，迁移文件执行时直接 NameError: name 'fde_api' is not defined。
    """
    if type_ == "type" and type(obj).__name__ in ("UTCDateTime", "UTCTimestamp"):
        autogen_context.imports.add("import fde_api.auth.models")
        return "sa.DateTime(timezone=True)"
    return False


def render_custom_types(type_: str, obj: object, autogen_context) -> str | bool:
    """v0.2 (PG 迁移): 自定义类型在迁移文件里的渲染。

    autogenerate 默认把 ``UTCDateTime()`` 渲染成
    ``fde_api.auth.models.UTCDateTime()``，但不会生成对应的 import，
    迁移文件执行时直接 NameError: name 'fde_api' is not defined。

    这里显式返回 ``sa.DateTime(timezone=True)``（PG 语义与 UTCDateTime 等价：
    UTCDateTime 本身就是「UTC 归一 + 存时区」），并把 import 补进迁移文件。
    """
    if type_ == "type" and type(obj).__name__ in ("UTCDateTime", "UTCTimestamp"):
        autogen_context.imports.add("import fde_api.auth.models")
        return "sa.DateTime(timezone=True)"
    return False


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_item=render_custom_types,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(settings.database_url, poolclass=NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_item=render_custom_types,
            # 测试环境按「每个迁移一个事务」跑（架构评估 P1-3 并行跑测）：
            # 一次 downgrade base 会连续 DROP 130 张表 + 数百个索引，全链单事务
            # ⇒ 每个 worker 同时持锁上千，4 worker 并发直接撑爆 PG 的 lock 表
            # （out of shared memory / HINT: increase max_locks_per_transaction）。
            # 逐迁移提交把持锁峰值降到单个迁移量级；**生产环境保持单事务**
            # （原子性语义不变——生产升级必须全成或全无）。
            transaction_per_migration=settings.env == "test",
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
