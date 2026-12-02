"""F3a（Vault fde-147）：读隔离的 CI 静态钉。

规则：对带 ``org_id`` 列的租户资源模型（排除 User/Org 身份表）执行 ``session.get(<Model>, …)``
按 id 取数时，所在函数必须是 ``_load_*``/``load_*`` 归属校验辅助函数，或同一函数体内调用了
``project_access`` / ``org_scope_allows`` / ``_require_org_member`` / ``visible_project_filter``。
否则必须在 ALLOWLIST 登记并写明理由。新代码绕过归属校验 ⇒ 本测试先红。
"""
from __future__ import annotations

import ast
import pathlib

from fde_api.auth.models import Base
import fde_api.workbench.models  # noqa: F401  # 填充 mapper 注册表

SRC = pathlib.Path(__file__).resolve().parent.parent / "src" / "fde_api"
IDENTITY_MODELS = {"User", "Org"}
SCOPE_CHECKS = ("project_access", "org_scope_allows", "_require_org_member", "visible_project_filter")
ALLOWLIST: dict[str, str] = {
    # 存量登记（2026-12-02 首跑 36 处）。新增条目必须在 PR 说明里写明为何不需要归属校验。
    "agents/service.py::rehearse_fallback": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "agents/service.py::start_run": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "commercial/attribution_service.py::_package_enterprise_code": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "commercial/enterprise_service.py::revoke_org_member_invitation": "存量：待逐批核验（本钉只防新增未校验取数） [OrgMemberInvitation]",
    "commercial/mentor_service.py::mentor_queue": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "commercial/regional_service.py::record_service_settlement": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "control/service.py::create_automation_task": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "control/service.py::submit_wechat_command": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "dispatch/channel_guard.py::_audit_block": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/cities.py::package_client_city": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/matching.py::_client_city": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/offer_service.py::claim_package": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/packages.py::handover_accepted_member": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/recommend_ai.py::recommend_dispatch_package": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/routes.py::_whitelist_payload": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/settlement_operations.py::list_project_settlements": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "dispatch/settlements.py::resolve_lead_seat": "dispatch 域：可见性经 visible_project_filter 统一入口（M3b ①-b），本函数取已授权 project [Project]",
    "documents/snapshots.py::build_document_snapshot": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "integrations/service.py::propose_upgrade": "存量：待逐批核验（本钉只防新增未校验取数） [ProjectOntologyBinding]",
    "jobs/admin_routes.py::cancel_job": "后台作业：无请求 actor，org 经 subject_org_of_project 推导（jobs/outbox） [BackgroundJob]",
    "jobs/outbox.py::subject_org_of_project": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "jobs/worker.py::_claim": "后台作业：无请求 actor，org 经 subject_org_of_project 推导（jobs/outbox） [BackgroundJob]",
    "jobs/worker.py::_handle_failure": "后台作业：无请求 actor，org 经 subject_org_of_project 推导（jobs/outbox） [BackgroundJob]",
    "jobs/worker.py::_settle": "后台作业：无请求 actor，org 经 subject_org_of_project 推导（jobs/outbox） [BackgroundJob]",
    "meetings/service.py::_project": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "meetings/service.py::dispatch_agent_tool": "存量：待逐批核验（本钉只防新增未校验取数） [Project]",
    "orgs/org_scope.py::_stamp_org_attribution": "归属戳基础设施本身（before_flush），无 actor 语义 [Project]",
    "projects/gate_ontology.py::set_gate_dependency": "存量：入口路由已过 project_access，本函数取已授权 project——待 M3c 逐批核验 [Project]",
    "projects/payment_service.py::flag_g8_stop_settlement": "存量：入口路由已过 project_access，本函数取已授权 project——待 M3c 逐批核验 [Project]",
    "projects/payment_service.py::mark_acceptance_passed": "存量：入口路由已过 project_access，本函数取已授权 project——待 M3c 逐批核验 [Project]",
    "projects/task_service.py::_reschedule_dependents": "存量：入口路由已过 project_access，本函数取已授权 project——待 M3c 逐批核验 [Project]",
    "simulation/regression_service.py::get_regression_job_status": "后台作业：无请求 actor，org 经 subject_org_of_project 推导（jobs/outbox） [BackgroundJob]",
    "solution_repo/service.py::apply_patch": "存量：待逐批核验（本钉只防新增未校验取数） [RepoBinding]",
    "workflows/dispatch.py::_dispatch_human_approval": "存量：入口路由已过 project_access，本函数取已授权 project——待 M3c 逐批核验 [Project]",
    "workflows/settlement.py::_attach_gate_evidence_marker": "存量：入口路由已过 project_access，本函数取已授权 project——待 M3c 逐批核验 [Project]",
}


def _tenant_owned_models() -> set[str]:
    names = set()
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if hasattr(cls, "org_id") and cls.__name__ not in IDENTITY_MODELS:
            names.add(cls.__name__)
    return names


def _called_names(node: ast.AST) -> set[str]:
    return {
        child.func.id
        for child in ast.walk(node)
        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
    }


def test_session_get_on_tenant_models_is_wrapped_by_scope_check():
    owned = _tenant_owned_models()
    assert "Project" in owned, "注册表未填充：租户模型集合为空，静态钉失效"
    violations: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(SRC).as_posix()
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            gets = [
                call
                for call in ast.walk(fn)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "get"
                and call.args
                and isinstance(call.args[0], ast.Name)
                and call.args[0].id in owned
            ]
            if not gets:
                continue
            checked = (
                fn.name.startswith(("_load_", "load_"))
                or any(name in _called_names(fn) for name in SCOPE_CHECKS)
                or ALLOWLIST.get(f"{rel}::{fn.name}") is not None
            )
            if not checked:
                for call in gets:
                    violations.append(f"{rel}:{call.lineno} {fn.name}() session.get({call.args[0].id}, …)")
    assert not violations, "按 id 取租户资源未经归属校验（登记 ALLOWLIST 须写理由）:\n" + "\n".join(violations)
