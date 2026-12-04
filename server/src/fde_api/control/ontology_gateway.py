"""D26 ontology MCP 工具桥（§9.1 分级 → integrations 项目级代理）。

工具参数 project_id/binding_id 定位项目绑定；本体版本与租户一律由服务端注入
（S-13 绑定 pinned_version_id + D10 project.org_id），Agent 不可指定或篡改
（§13 M4 条 1）；execution_id 为每次 AI 执行的可审计编号（§9.3 运行追溯——
代理层把调用方身份映射为 runtime requested_by，I4 审批分离在 runtime 强制）。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from fde_api.control.service import ControlServiceError

logger = logging.getLogger(__name__)
_FALLBACK = "本次工具调用失败。"


def _binding_upgrade_warning(session: Session, project_id: str, binding_id: str) -> str | None:
    """升级感知预检（§5.2 升级状态透传）：绑定处于升级过渡态时返回警告文本。

    非关键路径——任何异常均静默返回 None，不阻断主调用。
    仅检查本地 workbench 表（ProjectOntologyBinding / OntologyBindingUpgrade），
    不出站调用 ontology-service（避免额外延迟与熔断干扰）。
    """
    from sqlalchemy import select

    from fde_api.integrations.models import OntologyBindingUpgrade, ProjectOntologyBinding

    try:
        # 归属校验下沉进查询本身（WHERE id ∧ project_id）——租户资源按 id 取数
        # 须经归属校验（org_scope 静态钉），作用域查询比「get 后比较」更强：
        # 越权 id 在查询层就取不到，而非取到后再丢弃。
        binding = session.scalars(
            select(ProjectOntologyBinding).where(
                ProjectOntologyBinding.id == binding_id,
                ProjectOntologyBinding.project_id == project_id,
            )
        ).first()
        if binding is None:
            return None
        if binding.status == "upgrade_pending":
            return (
                f"[升级感知预检] 本体绑定 {binding_id!r} 正处于升级审批阶段"
                f"（当前钉版本 {binding.pinned_version!r}）。"
                "建议先确认升级审批结果，再执行 Action，避免在版本过渡期留下不一致留痕。"
            )
        pending = session.scalars(
            select(OntologyBindingUpgrade)
            .where(
                OntologyBindingUpgrade.binding_id == binding_id,
                OntologyBindingUpgrade.status == "proposed",
            )
            .limit(1)
        ).first()
        if pending is not None:
            return (
                f"[升级感知预检] 本体绑定 {binding_id!r} 存在待审批的升级方案"
                f"（目标版本 {pending.to_version!r}）。"
                "建议核对审批状态后再执行 Action。"
            )
    except Exception:  # noqa: BLE001
        logger.debug("_binding_upgrade_warning: 查询失败（静默）", exc_info=True)
    return None


def call_ontology_tool(
    session: Session, *, user: Any, name: str, arguments: dict[str, Any], execution_id: str
) -> Any:
    from fde_api.integrations import service as binding_service
    from fde_api.integrations.service import BindingError

    project_id = str(arguments.get("project_id", ""))
    binding_id = str(arguments.get("binding_id", ""))
    if not project_id or not binding_id:
        raise ControlServiceError("invalid_request", "project_id 与 binding_id 必填。", 400)
    try:
        if name == "ontology_logic_run":
            logic_key = str(arguments.get("logic_key", ""))
            if not logic_key:
                raise ControlServiceError("invalid_request", "logic_key 必填。", 400)
            return binding_service.run_binding_logic(
                actor=user,
                project_id=project_id,
                binding_id=binding_id,
                logic_key=logic_key,
                payload={"input": arguments.get("input") or {}},
            )
        if name == "ontology_action_propose":
            action_key = str(arguments.get("action_key", ""))
            if not action_key:
                raise ControlServiceError("invalid_request", "action_key 必填。", 400)
            # 升级感知预检（§5.2）：Action 提议前检查绑定版本过渡态，
            # 结果追加 _warnings 供模型感知，不阻断 I4 提议流程。
            upgrade_warning = _binding_upgrade_warning(session, project_id, binding_id)
            result = binding_service.propose_binding_action(
                actor=user,
                project_id=project_id,
                binding_id=binding_id,
                action_key=action_key,
                payload={"input": arguments.get("input") or {}},
            )
            if upgrade_warning and isinstance(result, dict):
                result.setdefault("_warnings", []).append(upgrade_warning)
            return result
        if name == "ontology_action_execute":
            action_key = str(arguments.get("action_key", ""))
            request_id = str(arguments.get("request_id", ""))
            if not action_key or not request_id:
                raise ControlServiceError(
                    "invalid_request", "action_key 与 request_id 必填。", 400
                )
            return binding_service.execute_binding_action(
                actor=user,
                project_id=project_id,
                binding_id=binding_id,
                action_key=action_key,
                payload={"request_id": request_id},
            )
        if name == "ontology_dry_validate":
            # AF0-C1（api-spec 1.3.6-af0）：纯候选预检——零状态变更，本体与钉版
            # 由绑定服务端注入（S-13），调用方只带 proposed_json（候选条目数组，
            # 与 ChangeSet.proposed_json 同形——WP1 收口批对齐实装语义，原对象
            # 形状会被真服务 422 拒收）。
            proposed_json = arguments.get("proposed_json")
            if not isinstance(proposed_json, list) or not all(
                isinstance(item, dict) for item in proposed_json
            ):
                raise ControlServiceError(
                    "invalid_request", "proposed_json 必须是候选条目数组。", 400
                )
            return binding_service.dry_validate_binding_candidate(
                actor=user,
                project_id=project_id,
                binding_id=binding_id,
                payload={"proposed_json": proposed_json},
            )
        raise ControlServiceError("invalid_tool", "工具或参数无效。", 400)
    except BindingError as exc:
        raise ControlServiceError(
            str(exc.code or "ontology_error"), str(exc) or _FALLBACK, int(exc.status)
        ) from exc
