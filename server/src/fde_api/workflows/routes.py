"""Workflow 路由（V3 T-W3/T-W5，设计 workflow-dag-v1 §5）。

§5 七条全部开放（T-W3 五条：定义/发布/发起/详情/平台模板；T-W5 两条：cancel/resume
运行生命周期）。平台模板定义（project_id NULL）的创建走内部/admin 通道，只开放只读列表。
V3 T-W6 桌面控制台补两条只读列表挂件（项目定义列表 / run 列表，均 can_view）——
§5 设计面不变，见 backlog T-W6 实施记录偏差注记。
"""
from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from fde_api.auth.decorators import require_auth
from fde_api.errors import error_response
from fde_api.extensions import db
from fde_api.plans import service as plans_service
from fde_api.plans.service import PlansServiceError
from fde_api.workflows import compiler, definition_service, draft_ai, executor
from fde_api.workflows import templates as workflow_templates
from fde_api.workflows.executor import WorkflowRunError

workflows_blueprint = Blueprint("workflows", __name__)


@workflows_blueprint.errorhandler(definition_service.WorkflowDefinitionError)
def definition_error(error):
    return error_response(error.code, error.message, error.status, error.detail or None)


@workflows_blueprint.errorhandler(WorkflowRunError)
def run_error(error):
    return error_response(error.code, error.message, error.status, error.detail or None)


def _payload() -> dict:
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise WorkflowRunError("invalid_request", "请求内容必须为 JSON 对象。", 400)
    return value


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflows")
@require_auth
def create_workflow_route(project_id):
    """建工作流定义草稿（can_manage）：环/未知引用/占位符违规 → 422 dag_invalid 带明细。"""
    payload = _payload()
    with db.session() as session, session.begin():
        executor.load_project(session, g.current_user, project_id, manage=True)
        definition = definition_service.create_definition(
            session,
            actor=g.current_user,
            project_id=project_id,
            name=payload.get("name"),
            dag=payload.get("dag"),
            description=payload.get("description"),
        )
        data = {"definition": definition_service.serialize_definition(definition)}
    return jsonify({"data": data, "error": None}), 201


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflows/<definition_id>/publish")
@require_auth
def publish_workflow_route(project_id, definition_id):
    """发布定义（admin）：锁版——dag_json 快照成不可变版本行。"""
    if g.current_user.role != "admin":
        raise WorkflowRunError("forbidden", "只有管理员可以发布工作流定义。", 403)
    with db.session() as session, session.begin():
        _project, definition = executor.load_definition(
            session, g.current_user, project_id, definition_id, manage=True
        )
        version = definition_service.publish_definition(
            session, actor=g.current_user, definition=definition
        )
        data = {
            "definition": definition_service.serialize_definition(definition),
            "version": version.version,
            "content_sha256": version.content_sha256,
        }
    return jsonify({"data": data, "error": None})


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflows/<definition_id>/runs")
@require_auth
def start_workflow_run_route(project_id, definition_id):
    """发起运行（can_manage）：{context?, idempotency_key?}；同幂等键返回既有 run。"""
    payload = _payload()
    if "context" in payload and payload["context"] is not None and not isinstance(
        payload["context"], dict
    ):
        raise WorkflowRunError("invalid_request", "context 必须是对象。", 400)
    if "idempotency_key" in payload and payload["idempotency_key"] is not None and not isinstance(
        payload["idempotency_key"], str
    ):
        raise WorkflowRunError("invalid_request", "idempotency_key 必须是字符串。", 400)
    with db.session() as session, session.begin():
        run, created = executor.start_run(
            session,
            actor=g.current_user,
            project_id=project_id,
            definition_id=definition_id,
            context=payload.get("context"),
            idempotency_key=payload.get("idempotency_key"),
        )
        data = {
            "run": executor.serialize_run(run, executor.ordered_nodes(session, run)),
            "created": created,
        }
    return jsonify({"data": data, "error": None}), (201 if created else 200)


@workflows_blueprint.get("/api/v1/projects/<project_id>/workflows")
@require_auth
def list_project_workflows_route(project_id):
    """项目内定义列表（can_view，新者在前）——V3 T-W6 桌面控制台补面（§5 七条之外的只读挂件）。"""
    with db.session() as session:
        project = executor.load_project(session, g.current_user, project_id, manage=False)
        data = {"items": definition_service.list_definitions(session, project_id=project.id)}
    return jsonify({"data": data, "error": None})


@workflows_blueprint.get("/api/v1/projects/<project_id>/workflow-runs")
@require_auth
def list_workflow_runs_route(project_id):
    """项目内 run 列表（can_view，新者在前，有界）——T-W6 补面；列表行不带 nodes。"""
    raw = request.args.get("limit")
    if raw is None:
        limit = executor.RUN_LIST_LIMIT_DEFAULT
    else:
        try:
            limit = int(raw)
        except ValueError:
            raise WorkflowRunError("invalid_request", "limit 必须是整数。", 400) from None
        if not 1 <= limit <= executor.RUN_LIST_LIMIT_MAX:
            raise WorkflowRunError(
                "invalid_request", f"limit 须在 1..{executor.RUN_LIST_LIMIT_MAX}。", 400
            )
    return jsonify(
        {
            "data": executor.list_project_runs(actor=g.current_user, project_id=project_id, limit=limit),
            "error": None,
        }
    )


@workflows_blueprint.get("/api/v1/projects/<project_id>/workflow-runs/<run_id>")
@require_auth
def get_workflow_run_route(project_id, run_id):
    """run + 节点态树（can_view）。"""
    return jsonify({"data": executor.get_run_detail(actor=g.current_user, project_id=project_id, run_id=run_id), "error": None})


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflow-runs/<run_id>/cancel")
@require_auth
def cancel_workflow_run_route(project_id, run_id):
    """取消运行（can_manage，幂等）：未执行节点 cancelled，已执行外呼不回收。"""
    return jsonify({"data": executor.cancel_run(actor=g.current_user, project_id=project_id, run_id=run_id), "error": None})


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflow-runs/<run_id>/resume")
@require_auth
def resume_workflow_run_route(project_id, run_id):
    """恢复失败运行（can_manage）：failed/skipped 节点放回 pending，重投 workflow.run。"""
    return jsonify({"data": executor.resume_run(actor=g.current_user, project_id=project_id, run_id=run_id), "error": None})


@workflows_blueprint.get("/api/v1/workflows")
@require_auth
def list_platform_workflows_route():
    """平台模板工作流（admin，project_id NULL）。"""
    return jsonify({"data": {"items": executor.list_platform_definitions(actor=g.current_user)}, "error": None})


# ---------------------------------------------------------------------------
# V3.1 P0-4：模板只读面 / draft-from-plan / validate 干跑（00-gap-register 4.7/4.8/4.9）
# 发布权限维持 admin-only（拍板项 D-2 裁决：试点期由 admin 发布）——上方 publish 路由不动。


@workflows_blueprint.errorhandler(PlansServiceError)
def plans_error(error):
    return error_response(error.code, error.message, error.status, error.detail or None)


@workflows_blueprint.get("/api/v1/workflow-templates")
@require_auth
def list_workflow_templates_route():
    """平台模板只读面（已认证；任务书 §8 GET /api/workflows/templates 语义）。

    与上方 admin 平台列表面分工：本路由面向项目成员的模板浏览（published
    才可见，dag 全文携带供「复制为项目草稿」），不含 draft/archived。
    """
    with db.session() as session:
        data = {"items": workflow_templates.list_published_templates(session)}
    return jsonify({"data": data, "error": None})


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflows/draft-from-plan")
@require_auth
def draft_workflow_from_plan_route(project_id):
    """从已批准/已发布交付方案生成定义草稿（can_manage；P0-4 4.8）。

    落库走既有 create_definition 通道（白名单全量复校），不建平行持久化路径；
    输出确定性由 compile_plan_workflow 纯函数保证（标题含 {{}} 已剔除）。
    """
    payload = _payload()
    plan_id = payload.get("plan_id")
    skill_ref = payload.get("implementation_skill_ref")
    if not isinstance(plan_id, str) or not plan_id.strip():
        raise WorkflowRunError("invalid_request", "plan_id 必填且须为字符串。", 400)
    if not isinstance(skill_ref, str) or not skill_ref.strip():
        raise WorkflowRunError("invalid_request", "implementation_skill_ref 必填且须为字符串。", 400)
    approval_capability = payload.get("approval_capability") or "workbench.write"
    if not isinstance(approval_capability, str):
        raise WorkflowRunError("invalid_request", "approval_capability 须为字符串。", 400)
    with db.session() as session, session.begin():
        executor.load_project(session, g.current_user, project_id, manage=True)
        plan = plans_service.load_plan_in_project(
            session, g.current_user, project_id, plan_id.strip(), manage=True
        )
        try:
            compiled = compiler.compile_plan_workflow(
                plans_service.serialize_plan(session, plan),
                implementation_skill_ref=skill_ref.strip(),
                approval_capability=approval_capability,
            )
        except compiler.DeliveryCompileError as error:
            code = error.args[0].split(":", 1)[0] if error.args else "invalid_plan"
            raise definition_service.WorkflowDefinitionError(code, str(error), 409) from error
        definition = definition_service.create_definition(
            session,
            actor=g.current_user,
            project_id=project_id,
            name=compiled["workflow_draft"]["name"],
            dag=compiled["workflow_draft"]["dag_json"],
            description=compiled["workflow_draft"]["description"],
        )
        data = {
            "definition": definition_service.serialize_definition(definition),
            "provenance": compiled["provenance"],
        }
    return jsonify({"data": data, "error": None}), 201


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflows/<definition_id>/validate")
@require_auth
def validate_workflow_route(project_id, definition_id):
    """定义干跑校验（can_view，零副作用；P0-4 4.9）：复用 validate_dag_against_registry。

    与 create/update/publish 内联校验同尺，只是把明细面（含告警）独立暴露，
    供发布前人工校验读。不落任何事件/行。
    """
    with db.session() as session:
        _project, definition = executor.load_definition(
            session, g.current_user, project_id, definition_id, manage=False
        )
        validation = definition_service.validate_dag_against_registry(session, definition.dag_json)
        data = {
            "valid": validation.ok,
            "errors": [issue.as_dict() for issue in validation.errors],
            "warnings": [issue.as_dict() for issue in validation.warnings],
            "order": list(validation.order),
            "version": definition.version,
            "content_sha256": definition.content_sha256,
        }
    return jsonify({"data": data, "error": None})


# ---------------------------------------------------------------------------
# AI 原生化 N3b（G-03）：DAG AI 起草——返件式草稿、业务域零落库（ADR v1 §3）
# 与 draft-from-plan 并列双来源、闸唯一（§4）：缺省腿（确定性编译器）零改动；
# 本路由只返回草稿＋validate 干跑明细，人工采纳走既有 create_definition→publish。


@workflows_blueprint.post("/api/v1/projects/<project_id>/workflows/generate-ai-draft")
@require_auth
def generate_ai_workflow_draft_route(project_id):
    """AI 起草 DAG 草稿（can_manage；N3b G-03，ADR v1 §3 返件式零落库）：

    输入域与 ``draft-from-plan`` 同尺（plan_id＋implementation_skill_ref＋
    approval_capability?，方案须 approved/published、技能须 published 白名单、
    capability 白名单，全部前置闸在 AI 调用前——零烧费）。响应只携带草稿 DAG
    ＋validate 干跑明细＋dag_sha256（**业务域表零写入**——事件与 ai_call_audits
    照常留痕＝审计面）；人工采纳走既有 create_definition→publish（三道干跑＋
    两道人工闸，AI 无旁路）。AI 通道故障按 DSH 同尺映射（503 可重试 / 409 终态）。
    """
    from fde_api.control.ai_server_client import DSHRuntimeError

    payload = _payload()
    plan_id = payload.get("plan_id")
    skill_ref = payload.get("implementation_skill_ref")
    if not isinstance(plan_id, str) or not plan_id.strip():
        raise WorkflowRunError("invalid_request", "plan_id 必填且须为字符串。", 400)
    if not isinstance(skill_ref, str) or not skill_ref.strip():
        raise WorkflowRunError("invalid_request", "implementation_skill_ref 必填且须为字符串。", 400)
    approval_capability = payload.get("approval_capability") or "workbench.write"
    if not isinstance(approval_capability, str):
        raise WorkflowRunError("invalid_request", "approval_capability 须为字符串。", 400)
    try:
        with db.session() as session, session.begin():
            project = executor.load_project(session, g.current_user, project_id, manage=True)
            plan = plans_service.load_plan_in_project(
                session, g.current_user, project_id, plan_id.strip(), manage=True
            )
            data = draft_ai.draft_workflow_dag(
                session,
                actor=g.current_user,
                project=project,
                plan=plans_service.serialize_plan(session, plan),
                implementation_skill_ref=skill_ref.strip(),
                approval_capability=approval_capability,
            )
    except DSHRuntimeError as error:
        return error_response(error.code, error.public_message, 503 if error.retryable else 409)
    return jsonify({"data": data, "error": None})
