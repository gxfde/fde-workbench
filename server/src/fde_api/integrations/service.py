"""项目本体绑定服务（V3.3 WP4 段 1）。

职责：绑定 CRUD + 升级留痕状态机 + 与 ontology-service 的一致性校验
（pinned_version_id 必须是 runtime 上真实存在的已发布版本，I5——draft 不可
被生产 Agent/Workflow 使用）。runtime 不可达 → 拒绝写（契约 §3：降级不降
红线，绑定是交付控制面写操作）。

评审加固（Fde-Ontology docs/v3.3/m2/02-code-review-workbench-2026-11-13.md）：
- W-C：全部端点项目访问控制（project_access.can_view；不存在/无权 → 404，
  S-01 不泄露存在性）；
- W-B/D10：I5 调用发 org 上下文 + 真实 project_id（段 2 起 org = 项目归属
  projects.org_id；段 1 的 FDE_ONTOLOGY_ORG_ID 配置已退役——租户身份不得
  来自外部配置，§15 红线）；
  approve 时对目标版本**再次** I5 复核（propose→approve 间版本可能下架；
  兼修"审批不触 runtime"的写不降级违约）；
- W-D：错误分型契约——runtime 404 → 409 version_not_published（spec：draft
  409）、401/403 → 502 runtime_auth（配置错误不伪装领域错误）；
- W-A/E：单活跃绑定（active_marker uq）+ upgrade_pending 生命周期 + retire 后
  可重绑 + 并发行锁 + 不泄内部异常文本。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from flask import current_app
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from fde_api.auth.models import User
from fde_api.errors import NOT_FOUND_MESSAGE
from fde_api.evidence.service import upsert_evidence
from fde_api.extensions import db
from fde_api.integrations.models import (
    ACTIVE_MARKER,
    OntologyBindingUpgrade,
    ProjectOntologyBinding,
    ProjectOntologyRole,
)
from fde_api.integrations.ontology_client import (
    OntologyAuthError,
    OntologyClient,
    OntologyClientError,
    OntologyConflict,
    OntologySnapshotIntegrityError,
    OntologyUnavailable,
)
from fde_api.projects.events import record_event
from fde_api.projects.permissions import project_access
from fde_api.workbench.models import Project

BINDING_ROLES = ("primary",)

# D16：批注回执的包 ID = 内容寻址 sha256（契约 §5：内容寻址，重复导出可检测）
_ANNOTATION_PACKAGE_ID = re.compile(r"^[0-9a-f]{64}$")
_ANNOTATION_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class BindingError(ValueError):
    """带 HTTP 状态的绑定业务错误。"""

    def __init__(self, message: str, status: int = 400, code: str = "binding_error") -> None:
        self.message = message
        self.status = status
        self.code = code
        super().__init__(message)


def ensure_enabled() -> None:
    """D12/D13：本体绑定面未启用 ⇒ 404（不确认面存在）。

    对齐主线 diagnostics_enabled 先例：蓝图无条件进 _BLUEPRINT_SPECS
    （蓝图注册表单一真身机器闸 P2-5），门控收敛在服务层——禁用面与
    不存在面不可区分，无存在性泄露；flag 关时不产生任何对本体运行时
    的出站调用（fail-closed，§15 红线）。

    D13：文案复用 `errors.NOT_FOUND_MESSAGE`——与「路径不存在」的全局 404
    信封**逐字节同形**（code/message/details 全同），未鉴权探针无法由
    响应差异反推该路径存在。
    """
    settings = current_app.config["SETTINGS"]
    if not getattr(settings, "ontology_enabled", False):
        raise BindingError(NOT_FOUND_MESSAGE, status=404, code="not_found")


def client_from_settings() -> OntologyClient:
    settings = current_app.config["SETTINGS"]
    assert settings.ontology_api_key is not None
    assert settings.ontology_signing_key is not None
    return OntologyClient(
        settings.ontology_base_url,
        settings.ontology_api_key.get_secret_value(),
        settings.ontology_signing_key.get_secret_value(),
        timeout=settings.ontology_timeout_seconds,
    )


def _validated_annotation(annotation: Mapping[str, Any]) -> dict[str, str | None]:
    """D16 批注回执入参校验（形状不合 ⇒ 400，零写入零出站）。

    契约（integration-contract §5 + data-model §162）：意见落 project_evidence，
    kind=ontology_annotation，captured_from=ontology_review:<package_id>；
    package_id 是内容寻址 sha256（64 hex）。
    """
    if not isinstance(annotation, Mapping):
        raise BindingError("annotation must be an object", code="invalid_request")
    package_id = str(annotation.get("review_package_id", "")).strip().lower()
    if not _ANNOTATION_PACKAGE_ID.fullmatch(package_id):
        raise BindingError(
            "annotation.review_package_id must be a 64-hex content address",
            code="invalid_request",
        )
    content_sha256 = str(annotation.get("content_sha256", "")).strip().lower()
    if not _ANNOTATION_SHA256.fullmatch(content_sha256):
        raise BindingError(
            "annotation.content_sha256 must be a 64-hex sha256",
            code="invalid_request",
        )
    source_uri = str(annotation.get("source_uri", "")).strip()
    if not 0 < len(source_uri) <= 500:
        raise BindingError(
            "annotation.source_uri must be a 1-500 character pointer",
            code="invalid_request",
        )
    origin = annotation.get("origin")
    if origin is not None:
        if not isinstance(origin, str) or len(origin) > 2000:
            raise BindingError(
                "annotation.origin must be a string of at most 2000 characters",
                code="invalid_request",
            )
        origin = origin.strip() or None
    return {
        "review_package_id": package_id,
        "content_sha256": content_sha256,
        "source_uri": source_uri,
        "origin": origin,
    }


def _record_annotation_receipt(
    session: Any, *, actor: User, project: Project, annotation: Mapping[str, Any]
) -> str:
    """D16：批注回执落 project_evidence（kind=ontology_annotation），返回证据行 id。

    幂等：指纹 (project_id, source_uri, content_sha256) 命中既有行则原样复用
    （证据不可变，不改写任何列）；新建行落审计事件（§15 写操作须审计）。
    """
    package_id = str(annotation["review_package_id"])
    row, created = upsert_evidence(
        session,
        project_id=project.id,
        kind="ontology_annotation",
        source_uri=str(annotation["source_uri"]),
        content_sha256=str(annotation["content_sha256"]),
        origin=annotation["origin"],
        captured_from=f"ontology_review:{package_id}",
        created_by_user_id=str(actor.id),
    )
    if created:
        record_event(
            session,
            actor,
            "evidence_registered",
            project,
            {
                "evidence_id": row.id,
                "kind": "ontology_annotation",
                "source_uri": str(annotation["source_uri"]),
                "content_sha256": str(annotation["content_sha256"]),
                "captured_from": f"ontology_review:{package_id}",
            },
        )
    return row.id


def _project_org(project: Project) -> str:
    """D10 段 2：I5 调用的 org 上下文 = **项目归属**（projects.org_id）。

    段 1 曾用 FDE_ONTOLOGY_ORG_ID 配置（orgs 轨道未合流时的唯一可用来源）；
    orgs 轨道合流后退役该配置——租户身份不得来自外部配置（§15 红线：不允许
    仅凭客户端/配置传来的租户身份就信任租户身份）。

    项目无 org 归属 ⇒ 409 project_org_missing（fail-closed）：判定发生在一切
    业务校验与**任何出站调用**之前——绑定面绝不以空 org 去打扰 runtime。
    """
    org_id = project.org_id
    if not org_id:
        raise BindingError(
            "project has no organization attribution (org_id is empty)",
            status=409,
            code="project_org_missing",
        )
    return org_id


def _verified_snapshot(
    client: OntologyClient,
    *,
    actor: User,
    org_id: str,
    ontology_id: str,
    version_id: str,
    project_id: str,
) -> dict[str, Any]:
    """I5：绑定仅指发布版本（draft 409；评审 W-D/W-B/D10）。"""
    try:
        body = client.get_version_snapshot(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=ontology_id,
            version_id=version_id,
        )
    except OntologyUnavailable as exc:
        # S-07/Vex M6 条件(a)：管理面文案零内部细节回显（内网 URL/路径），拓扑细节只在异常链
        raise BindingError(
            "ontology runtime unreachable", status=503, code="ontology_unavailable"
        ) from exc
    except OntologyAuthError as exc:
        # 配置错误（key 失效//org 错）必须显性暴露，不得伪装成领域错误
        raise BindingError(
            "ontology runtime rejected credentials (check FDE_ONTOLOGY_* config)",
            status=502,
            code="runtime_auth",
        ) from exc
    except OntologyConflict as exc:
        raise BindingError(
            "ontology runtime conflict during I5 verification",
            status=502,
            code="runtime_conflict",
        ) from exc
    except OntologySnapshotIntegrityError as exc:
        # S-13 fail-closed：快照 ETag 缺失/与文档重算不符——绝不消费可疑快照，
        # 管理面 502。S-07/Vex M6 条件(a)：完整性细节（锚值/原因码/拓扑）不进文案，
        # 只走异常链（服务端日志可见）。
        raise BindingError(
            "ontology snapshot integrity verification failed",
            status=502,
            code="snapshot_integrity",
        ) from exc
    except OntologyClientError as exc:
        # S-07/Vex M6 条件(a)：同上，5xx 状态码与路径不进管理面文案
        raise BindingError(
            "ontology runtime failure", status=502, code="runtime_error"
        ) from exc
    status = body.pop("_status", 500)
    if status != 200:
        raise BindingError(
            "pinned_version_id is not a published version on the runtime (I5)",
            status=409,
            code="version_not_published",
        )
    return body


def _load_accessible_project(session: Any, actor: User, project_id: str) -> Project:
    """W-C/S-01：项目不存在或无 view 权 → 统一 404（不泄露存在性）。"""
    project = session.get(Project, project_id)
    if project is None or not project_access(actor, project).can_view:
        raise BindingError("project not found", status=404, code="not_found")
    return project


def _pending_upgrades(session: Any, binding_id: str) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(OntologyBindingUpgrade)
        .where(OntologyBindingUpgrade.binding_id == binding_id)
        .order_by(OntologyBindingUpgrade.created_at)
    ).all()
    return [u.snapshot() for u in rows]


def list_bindings(*, actor: User, project_id: str) -> list[dict[str, Any]]:
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    _load_accessible_project(session, actor, project_id)
    bindings = session.scalars(
        select(ProjectOntologyBinding)
        .where(ProjectOntologyBinding.project_id == project_id)
        .order_by(ProjectOntologyBinding.created_at)
    ).all()
    out = []
    for b in bindings:
        item = b.snapshot()
        item["pending_upgrades"] = _pending_upgrades(session, b.id)  # 审批人发现入口（评审）
        out.append(item)
    return out


def create_binding(*, actor: User, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_enabled()
    ontology_id = str(payload.get("ontology_id", "")).strip()
    version_id = str(payload.get("pinned_version_id", "")).strip()
    if not ontology_id or not version_id:
        raise BindingError("ontology_id and pinned_version_id are required", code="invalid_request")
    binding_role = str(payload.get("binding_role", "primary"))
    if binding_role not in BINDING_ROLES:
        raise BindingError(
            f"binding_role must be one of {BINDING_ROLES}", code="invalid_request"
        )
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    try:
        with session.begin():
            project = _load_accessible_project(session, actor, project_id)
            # D10 段 2：org 上下文取自项目归属（fail-closed：无 org 即拒写，
            # 且发生在任何出站调用之前）
            org_id = _project_org(project)
            client = client_from_settings()
            verified = _verified_snapshot(
                client, actor=actor, org_id=org_id, ontology_id=ontology_id,
                version_id=version_id, project_id=project_id,
            )
            # 重绑允许：仅 active/upgrade_pending 占位（retired 可重绑，评审 W-A）
            dup = session.scalars(
                select(ProjectOntologyBinding).where(
                    ProjectOntologyBinding.project_id == project_id,
                    ProjectOntologyBinding.ontology_id == ontology_id,
                    ProjectOntologyBinding.active_marker.is_not(None),
                )
            ).first()
            if dup is not None:
                raise BindingError(
                    "project already bound to this ontology", status=409, code="binding_exists"
                )
            binding = ProjectOntologyBinding(
                org_id=org_id,
                project_id=project_id,
                ontology_id=ontology_id,
                pinned_version_id=version_id,
                # 以 runtime 核实响应回填版本标签（不信任客户端自报，评审 W-D）
                pinned_version=str(verified.get("version", ""))[:32],
                binding_role=binding_role,
                status="active",
                active_marker=ACTIVE_MARKER,
                bound_by_user_id=str(actor.id),
            )
            session.add(binding)
            session.flush()
            return binding.snapshot()
    except BindingError:
        raise
    except IntegrityError as exc:
        raise BindingError(
            "project already bound to this ontology", status=409, code="binding_exists"
        ) from exc
    except Exception as exc:
        current_app.logger.exception("create_binding failed")
        raise BindingError("binding failed", status=500, code="binding_failed") from exc


def propose_upgrade(
    *, actor: User, project_id: str, binding_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    ensure_enabled()
    to_version_id = str(payload.get("to_version_id", "")).strip()
    if not to_version_id:
        raise BindingError("to_version_id is required", code="invalid_request")
    # §5.2："版本升级必须有差异审查"——差异材料与变更集指针缺一不可（评审 W-D）
    diff_summary = str(payload.get("diff_summary", "")).strip()
    source_change_set_id = str(payload.get("source_change_set_id", "")).strip()
    if not diff_summary or not source_change_set_id:
        raise BindingError(
            "diff_summary and source_change_set_id are required for upgrade review (§5.2)",
            code="invalid_request",
        )
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    try:
        with session.begin():
            project = _load_accessible_project(session, actor, project_id)
            org_id = _project_org(project)
            binding = session.get(ProjectOntologyBinding, binding_id)
            if (
                binding is None
                or binding.project_id != project_id
                or binding.status not in ("active",)
            ):
                raise BindingError("binding not found", status=404, code="not_found")
            if binding.org_id != org_id:
                raise BindingError(
                    "binding organization attribution mismatch (project re-attributed)",
                    status=409,
                    code="binding_org_mismatch",
                )
            # 行锁串行化并发提案（评审 W-A：双提案竞态）
            binding = session.scalars(
                select(ProjectOntologyBinding)
                .where(ProjectOntologyBinding.id == binding_id)
                .with_for_update()
            ).first()
            assert binding is not None  # 上一步已验存在
            if to_version_id == binding.pinned_version_id:
                raise BindingError("upgrade target equals current pin", code="invalid_request")
            client = client_from_settings()
            verified = _verified_snapshot(
                client, actor=actor, org_id=org_id, ontology_id=binding.ontology_id,
                version_id=to_version_id, project_id=project_id,
            )
            pending = session.scalars(
                select(OntologyBindingUpgrade).where(
                    OntologyBindingUpgrade.binding_id == binding_id,
                    OntologyBindingUpgrade.status == "proposed",
                )
            ).first()
            if pending is not None:
                raise BindingError(
                    "an upgrade proposal is already pending", status=409, code="upgrade_pending"
                )
            upgrade = OntologyBindingUpgrade(
                binding_id=binding_id,
                from_version_id=binding.pinned_version_id,
                to_version_id=to_version_id,
                to_version=str(verified.get("version", ""))[:32],
                diff_summary=diff_summary,
                source_change_set_id=source_change_set_id,
                status="proposed",
                proposed_by_user_id=str(actor.id),
            )
            session.add(upgrade)
            binding.status = "upgrade_pending"  # data-model §3 状态位
            binding.version += 1
            session.flush()
            return upgrade.snapshot()
    except BindingError:
        raise
    except IntegrityError as exc:
        raise BindingError(
            "an upgrade proposal is already pending", status=409, code="upgrade_pending"
        ) from exc
    except Exception as exc:
        current_app.logger.exception("propose_upgrade failed")
        raise BindingError("upgrade proposal failed", status=500, code="upgrade_proposal_failed") from exc


def approve_upgrade(
    *,
    actor: User,
    project_id: str,
    binding_id: str,
    upgrade_id: str,
    decision: str,
    annotation: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    ensure_enabled()
    if decision not in ("approved", "rejected"):
        raise BindingError("decision must be approved|rejected", code="invalid_request")
    # D16：批注入参形状校验先于一切（零写入、零出站）
    validated = _validated_annotation(annotation) if annotation is not None else None
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    try:
        with session.begin():
            project = _load_accessible_project(session, actor, project_id)
            org_id = _project_org(project)
            # 行锁串行化：propose/approve/approve 竞态统一收敛（评审 W-A/E）
            binding = session.scalars(
                select(ProjectOntologyBinding)
                .where(ProjectOntologyBinding.id == binding_id)
                .with_for_update()
            ).first()
            if (
                binding is None
                or binding.project_id != project_id
                or binding.status != "upgrade_pending"
            ):
                raise BindingError("binding not found", status=404, code="not_found")
            if binding.org_id != org_id:
                raise BindingError(
                    "binding organization attribution mismatch (project re-attributed)",
                    status=409,
                    code="binding_org_mismatch",
                )
            upgrade = session.scalars(
                select(OntologyBindingUpgrade)
                .where(OntologyBindingUpgrade.id == upgrade_id)
                .with_for_update()
            ).first()
            if upgrade is None or upgrade.binding_id != binding_id:
                raise BindingError("upgrade proposal not found", status=404, code="not_found")
            if upgrade.status != "proposed":
                raise BindingError(
                    "upgrade proposal already acted", status=409, code="upgrade_already_acted"
                )
            if upgrade.proposed_by_user_id == str(actor.id):
                raise BindingError(
                    "proposer cannot approve own upgrade (I4)", status=403, code="self_approval"
                )
            # D16：批注回执入 evidence（审批/升级须留证据，§15）
            if validated is not None:
                upgrade.annotation_evidence_id = _record_annotation_receipt(
                    session, actor=actor, project=project, annotation=validated
                )
            if decision == "approved":
                # approve 时点二次 I5（写不降级 + propose→approve 间版本可能下架）
                client = client_from_settings()
                verified = _verified_snapshot(
                    client, actor=actor, org_id=org_id, ontology_id=binding.ontology_id,
                    version_id=upgrade.to_version_id, project_id=project_id,
                )
                # retire 旧行不删行（§5.2 保留历史绑定），新 pin 落 active 行
                binding.status = "retired"
                binding.active_marker = None
                binding.version += 1
                successor = ProjectOntologyBinding(
                    org_id=org_id,
                    project_id=project_id,
                    ontology_id=binding.ontology_id,
                    pinned_version_id=upgrade.to_version_id,
                    pinned_version=str(verified.get("version", ""))[:32],
                    binding_role=binding.binding_role,
                    status="active",
                    active_marker=ACTIVE_MARKER,
                    bound_by_user_id=str(actor.id),
                    approved_by_user_id=str(actor.id),
                )
                session.add(successor)
            else:
                # rejected → 绑定恢复 active（upgrade_pending 是暂挂态，评审 W-A）
                binding.status = "active"
                binding.active_marker = ACTIVE_MARKER
                binding.version += 1
            upgrade.status = decision
            upgrade.approved_by_user_id = str(actor.id)
            upgrade.acted_at = datetime.now(UTC)
            session.flush()
            return successor.snapshot() if decision == "approved" else upgrade.snapshot()
    except BindingError:
        raise
    except IntegrityError as exc:
        current_app.logger.exception("approve_upgrade integrity failure")
        raise BindingError(
            "upgrade approval conflict", status=409, code="upgrade_conflict"
        ) from exc
    except Exception as exc:
        current_app.logger.exception("approve_upgrade failed")
        raise BindingError("upgrade approval failed", status=500, code="upgrade_approval_failed") from exc


# ---- M3 数据接地质量检查与双层血缘只读代理（D21 / WP4③）----


def _load_active_binding_for_project(
    session: Any, actor: User, project_id: str, binding_id: str
) -> tuple[str, ProjectOntologyBinding]:
    """校验项目访问权（S-01）+ 提取项目 org_id（D10）+ 锁定活跃绑定（S-13）。"""
    project = _load_accessible_project(session, actor, project_id)
    org_id = _project_org(project)
    binding = session.get(ProjectOntologyBinding, binding_id)
    if (
        binding is None
        or binding.project_id != project_id
        or binding.status not in ("active", "upgrade_pending")
    ):
        raise BindingError("binding not found", status=404, code="not_found")
    if binding.org_id != org_id:
        raise BindingError(
            "binding organization attribution mismatch (project re-attributed)",
            status=409,
            code="binding_org_mismatch",
        )
    return org_id, binding


def _translate_runtime_call(call_fn: Any) -> dict[str, Any]:
    """统一映射 OntologyClient / MockOntologyAdapter 异常到显性 BindingError（§14-4 禁吞错）。"""
    try:
        body: dict[str, Any] = call_fn()
    except OntologyUnavailable as exc:
        # S-07/Vex M6 条件(a)：管理面文案零内部细节回显（内网 URL/路径），拓扑细节只在异常链
        raise BindingError(
            "ontology runtime unreachable", status=503, code="ontology_unavailable"
        ) from exc
    except OntologyAuthError as exc:
        # 授权拒绝（403 body.code=forbidden，如 I4 自批）是调用方语义错 → 原样
        # 403 透传；凭据被拒（401 unauthorized）才是配置错误 → 502 告警
        # （M4 演练 D4 实证缺陷：两者曾混为一谈）
        body = getattr(exc, "body", {}) or {}
        if str(body.get("code", "")) == "forbidden":
            raise BindingError(
                str(body.get("message", "forbidden")), status=403, code="forbidden"
            ) from exc
        raise BindingError(
            "ontology runtime rejected credentials (check FDE_ONTOLOGY_* config)",
            status=502,
            code="runtime_auth",
        ) from exc
    except OntologyConflict as exc:
        # S-07/Vex M6 条件(a)：runtime 409 响应体细节不透管理面
        raise BindingError(
            "ontology runtime conflict", status=409, code="runtime_conflict"
        ) from exc
    except OntologyClientError as exc:
        # S-07/Vex M6 条件(a)：同上，5xx 状态码与路径不进管理面文案
        raise BindingError(
            "ontology runtime failure", status=502, code="runtime_error"
        ) from exc
    status = int(body.pop("_status", 500))
    if status == 404:
        raise BindingError(
            str(body.get("message", "grounding target not found on runtime")),
            status=404,
            code="not_found",
        )
    if status == 429:
        raise BindingError(
            str(body.get("message", "ontology connector rate limited")),
            status=429,
            code="rate_limited",
        )
    if status >= 400:
        raise BindingError(
            str(body.get("message", "ontology runtime request rejected")),
            status=status,
            code=str(body.get("code", "runtime_rejected")),
        )
    return body


def check_binding_grounding(
    *, actor: User, project_id: str, binding_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """D21 / WP4③：触发项目已固定本体版本的对象类型接地质量检查（强制 pinned_version_id）。"""
    ensure_enabled()
    object_type_key = str(payload.get("object_type_key", "")).strip()
    if not object_type_key:
        raise BindingError("object_type_key is required", code="invalid_request")
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    return _translate_runtime_call(
        lambda: client.check_grounding(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            version_id=binding.pinned_version_id,
            object_type_key=object_type_key,
        )
    )


def get_binding_lineage(
    *,
    actor: User,
    project_id: str,
    binding_id: str,
    object_type: str | None = None,
    object_ref_id: str | None = None,
) -> dict[str, Any]:
    """D21 / WP4③：只读查询项目已固定本体版本的双层血缘（强制 pinned_version_id）。"""
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    clean_ot = object_type.strip() if isinstance(object_type, str) and object_type.strip() else None
    clean_ref = (
        object_ref_id.strip() if isinstance(object_ref_id, str) and object_ref_id.strip() else None
    )
    return _translate_runtime_call(
        lambda: client.get_lineage(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            version_id=binding.pinned_version_id,
            object_type=clean_ot,
            object_ref_id=clean_ref,
        )
    )



def run_binding_logic(
    *,
    actor: Any,
    project_id: str,
    binding_id: str,
    logic_key: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """D24 / §13 M4 条 1：项目已固定版本 Logic 执行（强制 pinned_version_id 与 org_id）。

    请求体伪造的 pinned_version_id / org_id 一律忽略（S-13/D10 服务端注入，D26）。
    """
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    input_payload = payload.get("input")
    if not isinstance(input_payload, dict):
        raise BindingError("input must be a JSON object", status=400, code="invalid_request")
    return _translate_runtime_call(
        lambda: client.run_logic(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            version_id=binding.pinned_version_id,
            logic_key=logic_key,
            input_payload=input_payload,
        )
    )


def propose_binding_action(
    *,
    actor: Any,
    project_id: str,
    binding_id: str,
    action_key: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """D25/D28 / 条 5：提议受控动作（runtime 默认 dry-run 出 dry_run_result，零副作用）。"""
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    input_payload = payload.get("input")
    if not isinstance(input_payload, dict):
        raise BindingError("input must be a JSON object", status=400, code="invalid_request")
    return _translate_runtime_call(
        lambda: client.propose_action(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            action_key=action_key,
            version_id=binding.pinned_version_id,
            input_payload=input_payload,
        )
    )


def approve_binding_action(
    *,
    actor: Any,
    project_id: str,
    binding_id: str,
    request_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """D28 / 条 6：审批代理（I4 自批语义由 runtime 强制；requested_by 即调用方映射）。

    M7 / S-21：``role`` 不再是「请求体自报即认」——先按 project_ontology_roles
    核该身份在本项目上被授予的角色集合，请求角色 ∉ 授予集合 ⇒ 403（fail-closed，
    发生在任何出站调用之前）；放行时把**授予集合**签进 X-FDE-Context 的 roles
    声明（进 HMAC 覆盖面），runtime 侧再校验「投票角色 ∈ 声明角色」与「三必签
    角色异人」。两侧都认同一份授权事实——角色真身只在 Workbench 一处。
    """
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    role = str(payload.get("role", ""))
    decision = str(payload.get("decision", ""))
    if not role or not decision:
        raise BindingError("role and decision are required", status=400, code="invalid_request")
    granted = granted_ontology_roles(session, project_id=project_id, user_id=str(actor.id))
    if role not in granted:
        raise BindingError(
            f"role {role!r} is not granted to this actor on project {project_id}",
            status=403,
            code="role_not_granted",
        )
    comment = payload.get("comment")
    return _translate_runtime_call(
        lambda: client.approve_action(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            request_id=request_id,
            role=role,
            decision=decision,
            comment=str(comment) if isinstance(comment, str) and comment else None,
            roles=granted,
        )
    )


def get_binding_action(
    *, actor: Any, project_id: str, binding_id: str, request_id: str
) -> dict[str, Any]:
    """D28：只读查询 ActionRequest 状态机当前态 + 审批留痕。"""
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    return _translate_runtime_call(
        lambda: client.get_action_request(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            request_id=request_id,
        )
    )


def dry_validate_binding_candidate(
    *,
    actor: Any,
    project_id: str,
    binding_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """AF0-C1（api-spec 1.3.6-af0）：项目绑定 pinned 版本上的纯候选预检。

    S-13：ontology_id 与 pinned_version 由服务端从绑定注入，调用方只带
    proposed_json；零状态变更（服务端按 1.3.6-af0 契约刻意零写——Workbench
    侧直连循环路径现无持久审计留痕，工具 trace 仅存活于本轮上下文；持久
    审计归属 AF1 工程台审计面设计挂账）。violations/conflict 为 200 结果。
    """
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    proposed_json = payload.get("proposed_json")
    if not isinstance(proposed_json, list) or not all(
        isinstance(item, dict) for item in proposed_json
    ):
        raise BindingError(
            "proposed_json must be a list of candidate items",
            status=400,
            code="invalid_request",
        )
    return _translate_runtime_call(
        lambda: client.dry_validate_change_set(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            version_id=binding.pinned_version_id,
            proposed_json=proposed_json,
        )
    )


def execute_binding_action(
    *,
    actor: Any,
    project_id: str,
    binding_id: str,
    action_key: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """D28 / 条 6：执行代理（仅 approved 可执行——runtime 强制；MCP 执行档走强授权面）。"""
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    org_id, binding = _load_active_binding_for_project(session, actor, project_id, binding_id)
    client = client_from_settings()
    request_id = str(payload.get("request_id", ""))
    if not request_id:
        raise BindingError("request_id is required", status=400, code="invalid_request")
    return _translate_runtime_call(
        lambda: client.execute_action(
            actor_id=str(actor.id),
            org_id=org_id,
            project_id=project_id,
            ontology_id=binding.ontology_id,
            action_key=action_key,
            request_id=request_id,
        )
    )


def _trustboard_delivery_payload(issued: dict[str, Any]) -> dict[str, Any]:
    """从 runtime **已翻译**响应体收敛为**最小暴露**载荷。

    runtime 响应里同时含会话令牌（`token`）——那是程序化消费的常驻凭据，
    **不回吐给 Workbench 调用方**（凭据最小暴露）：只给一次性消费的交付链接
    与到期时刻。注意入参是 `_translate_runtime_call` 归一后的响应体（`_status`
    已被其弹出）——本函数不再触 runtime 异常面。
    """
    delivery_path = str(issued.get("delivery_path", "")).strip()
    if not delivery_path:
        raise BindingError(
            "delivery link issuance failed", status=502, code="delivery_link_failed"
        )
    return {
        "delivery_path": delivery_path,
        "expires_at": issued.get("handover_expires_at") or issued.get("expires_at"),
        "single_use": True,
    }


def issue_trustboard_delivery_link(*, actor: User, project_id: str) -> dict[str, Any]:
    """签发 TrustBoard 客户只读看板交付链接（M6-WP6；M6-WP6-R4 单次消费口径）。

    - 链接**不落库、不进日志**：响应 no-store（路由层设头）；
    - 项目无 active 绑定 → 404（不泄露存在性）；项目无 org 归属 → 409 fail-closed；
    - 每次调用换一枚**新**链接（交付链接一次性消费：换设备/浏览器须重新签发）。
    """
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    project = _load_accessible_project(session, actor, project_id)
    org_id = _project_org(project)
    binding = session.scalars(
        select(ProjectOntologyBinding).where(
            ProjectOntologyBinding.project_id == project_id,
            ProjectOntologyBinding.status == "active",
            ProjectOntologyBinding.active_marker.is_not(None),
        )
    ).first()
    if binding is None:
        raise BindingError("project has no active ontology binding", status=404, code="not_found")
    # 只读路径不持事务：出站调用（换交付链接）前无写操作，与 list_bindings 一致——
    # 不把 DB 事务挂在网络调用上。
    client = client_from_settings()
    try:
        # 先经 _translate_runtime_call 归一 runtime 响应（异常映射 + 弹 _status），
        # 再收敛最小暴露载荷——载荷推导不得夹进翻译 lambda（翻译只认原始响应体）。
        issued = _translate_runtime_call(
            lambda: client.issue_trustboard_delivery_link(
                actor_id=str(actor.id),
                org_id=org_id,
                project_id=project_id,
                ontology_id=binding.ontology_id,
            )
        )
        return _trustboard_delivery_payload(issued)
    except BindingError:
        raise
    except Exception as exc:
        current_app.logger.exception("issue_trustboard_delivery_link failed")
        raise BindingError(
            "delivery link issuance failed", status=500, code="delivery_link_failed"
        ) from exc


# ---- M7 / S-21：本体审批角色的真身（project_ontology_roles） ----
#
# runtime 的审批角色此前取自请求体自报（一个非提议人可连投三票）。M7 起角色
# 的真身落本表：谁被授予了哪些本体审批角色。派生出的授予集合签进
# X-FDE-Context 的 roles（进 HMAC 覆盖面），runtime 据此校验投票角色。
#
# 授权责任：授予/撤销走管理面（路由层 admin / project_lead 闸）；读取与派生
# 走项目访问权（W-C/S-01：不存在或无权 → 404，不泄露存在性）。

ONTOLOGY_APPROVAL_ROLES = ("business_owner", "model_consultant", "data_owner", "risk")


def granted_ontology_roles(session: Any, *, project_id: str, user_id: str) -> tuple[str, ...]:
    """派生该身份在本项目上被授予的本体审批角色（去重排序，空集合=无授权）。

    fail-closed 的关键：返回空集合时 runtime 在 signed_roles 档一律 403
    （"signed context declares no roles"）——「没授予」不可被读成「默认有」。
    """
    rows = session.scalars(
        select(ProjectOntologyRole.role).where(
            ProjectOntologyRole.project_id == project_id,
            ProjectOntologyRole.user_id == user_id,
        )
    ).all()
    return tuple(sorted({str(role) for role in rows}))


def list_ontology_roles(*, actor: User, project_id: str) -> list[dict[str, Any]]:
    """列出项目上的本体审批角色授予（读面，项目访问权闸）。"""
    ensure_enabled()
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    _load_accessible_project(session, actor, project_id)
    rows = session.scalars(
        select(ProjectOntologyRole)
        .where(ProjectOntologyRole.project_id == project_id)
        .order_by(ProjectOntologyRole.created_at)
    ).all()
    return [row.snapshot() for row in rows]


def grant_ontology_roles(
    *, actor: User, project_id: str, payload: dict[str, Any]
) -> list[dict[str, Any]]:
    """授予本体审批角色（管理面；路由层限 admin / project_lead）。

    幂等：同一 (project, user, role) 重复授予返回既有行（不新增、不报错）；
    目标用户必须是项目可见成员（否则该授权无意义）。
    """
    ensure_enabled()
    user_id = str(payload.get("user_id", "")).strip()
    raw_roles = payload.get("roles")
    if not user_id:
        raise BindingError("user_id is required", code="invalid_request")
    if isinstance(raw_roles, str):
        raw_roles = [raw_roles]
    if not isinstance(raw_roles, list) or not raw_roles:
        raise BindingError("roles must be a non-empty list", code="invalid_request")
    normalized: list[str] = []
    for raw in raw_roles:
        role = str(raw).strip()
        if role not in ONTOLOGY_APPROVAL_ROLES:
            raise BindingError(
                f"role must be one of {ONTOLOGY_APPROVAL_ROLES}", code="invalid_request"
            )
        if role not in normalized:
            normalized.append(role)
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    try:
        with session.begin():
            project = _load_accessible_project(session, actor, project_id)
            org_id = _project_org(project)
            target = session.get(User, user_id)
            if target is None:
                raise BindingError("user not found", status=404, code="not_found")
            if not project_access(target, project).can_view:
                raise BindingError("user is not a member of this project", code="invalid_request")
            granted: list[ProjectOntologyRole] = []
            for role in normalized:
                existing = session.scalars(
                    select(ProjectOntologyRole).where(
                        ProjectOntologyRole.project_id == project_id,
                        ProjectOntologyRole.user_id == user_id,
                        ProjectOntologyRole.role == role,
                    )
                ).first()
                if existing is not None:
                    granted.append(existing)
                    continue
                row = ProjectOntologyRole(
                    org_id=org_id,
                    project_id=project_id,
                    user_id=user_id,
                    role=role,
                    granted_by_user_id=str(actor.id),
                )
                session.add(row)
                granted.append(row)
            session.flush()
            return [row.snapshot() for row in granted]
    except BindingError:
        raise
    except IntegrityError as exc:
        raise BindingError(
            "ontology role already granted", status=409, code="base_conflict"
        ) from exc


def revoke_ontology_role(
    *, actor: User, project_id: str, user_id: str, role: str
) -> dict[str, Any]:
    """撤销一条本体审批角色授予（管理面；不存在的授予 → 404，不泄露存在性）。"""
    ensure_enabled()
    normalized = str(role).strip()
    if normalized not in ONTOLOGY_APPROVAL_ROLES:
        raise BindingError(
            f"role must be one of {ONTOLOGY_APPROVAL_ROLES}", code="invalid_request"
        )
    session = db.session()  # session-lifetime: H-05 teardown_appcontext 兜底统一关闭
    try:
        with session.begin():
            _load_accessible_project(session, actor, project_id)
            row = session.scalars(
                select(ProjectOntologyRole).where(
                    ProjectOntologyRole.project_id == project_id,
                    ProjectOntologyRole.user_id == user_id,
                    ProjectOntologyRole.role == normalized,
                )
            ).first()
            if row is None:
                raise BindingError("ontology role grant not found", status=404, code="not_found")
            snapshot = row.snapshot()
            session.delete(row)
            session.flush()
            return snapshot
    except BindingError:
        raise
    except IntegrityError as exc:
        raise BindingError("ontology role revoke failed", status=409, code="base_conflict") from exc
