"""升级感知预检钉（§5.2 升级状态透传——绑定升级「待处理」主动提示）。

**行为契约**：
  - 绑定处于 ``upgrade_pending``（升级审批过渡态）或存在 ``proposed`` 状态的
    升级方案时，``ontology_action_propose`` 的返回体追加 ``_warnings`` 数组，
    元素为升级感知预检文本——**供模型感知，不阻断 I4 提议流程**（提议≠审批≠执行，
    预检只提示不代替人决策）。
  - 升级态不在本绑定上、或绑定状态正常且无待审批升级时，返回体**不含**
    ``_warnings`` 键（不制造噪声）。

**非关键路径**：预检只读本地 workbench 表（不出站调用 ontology-service——
避免额外延迟与熔断干扰），任何异常均静默降级为「无警告」，**不得阻断主调用**。

本钉用替身 session（零 DB、零出站）覆盖四条判定分支。
"""
from __future__ import annotations

from typing import Any, cast

import pytest
from sqlalchemy.orm import Session

from fde_api.control import ontology_gateway
from fde_api.control.service import ControlServiceError


class _User:
    id = "u-1"


class _FakeBinding:
    def __init__(self, *, project_id: str = "p1", status: str = "active",
                 pinned_version: str = "v1") -> None:
        self.project_id = project_id
        self.status = status
        self.pinned_version = pinned_version


class _FakeUpgrade:
    def __init__(self, *, to_version: str = "v2") -> None:
        self.to_version = to_version


class _FakeScalars:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def first(self) -> Any:
        return self._rows[0] if self._rows else None


class _FakeSession:
    """最小语句感知替身：只实现预检用到的 ``scalars``。

    预检第 1 次 scalars＝绑定查询（归属过滤已在 SQL 里：WHERE id ∧ project_id，
    org_scope 静态钉禁 session.get 按租户 id 直取）。替身按「编译后的 SQL 是否
    含该绑定的 project_id」决定是否放行绑定行——跨项目绑定时真实查询取不到行，
    替身同样取不到，从形状上钉住归属过滤在查询里而非事后比较。
    """

    def __init__(self, *, binding: Any = None, pending: Any = None) -> None:
        self._binding = binding
        self._pending = pending

    def scalars(self, statement: Any) -> _FakeScalars:
        sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
        if self._binding is not None and self._binding.project_id in sql:
            return _FakeScalars([self._binding])
        if self._pending is not None and self._binding is not None:
            # 升级查询只在绑定行已取到后才发生（binding_id 已被归属查询证实）
            return _FakeScalars([self._pending])
        return _FakeScalars([])


def _propose(
    monkeypatch: pytest.MonkeyPatch, session: Any,
) -> dict[str, Any]:
    """跑一次 propose 分支，返回工具返回体。"""

    def fake_propose(*, actor, project_id, binding_id, action_key, payload):
        return {"dry_run_result": {"action_key": action_key}, "status": "proposed"}

    from fde_api.integrations import service as binding_service

    monkeypatch.setattr(binding_service, "propose_binding_action", fake_propose)
    return ontology_gateway.call_ontology_tool(
        cast(Session, session),
        user=_User(),
        name="ontology_action_propose",
        arguments={"project_id": "p1", "binding_id": "b1", "action_key": "a-1"},
        execution_id="e1",
    )


def test_upgrade_pending_binding_yields_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """绑定处于 upgrade_pending → 追加升级感知预检警告（不阻断提议）。"""
    out = _propose(
        monkeypatch,
        _FakeSession(binding=_FakeBinding(status="upgrade_pending", pinned_version="v1")),
    )
    assert out["status"] == "proposed"  # 提议本身照常落地
    warnings = out.get("_warnings")
    assert isinstance(warnings, list) and len(warnings) == 1, out
    assert "升级感知预检" in warnings[0]
    assert "upgrade_pending" in warnings[0] or "升级审批阶段" in warnings[0]


def test_pending_upgrade_proposal_yields_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """绑定状态正常但存在 proposed 升级方案 → 同样追加预检警告。"""
    out = _propose(
        monkeypatch,
        _FakeSession(binding=_FakeBinding(status="active"), pending=_FakeUpgrade(to_version="v2")),
    )
    warnings = out.get("_warnings")
    assert isinstance(warnings, list) and len(warnings) == 1, out
    assert "待审批的升级方案" in warnings[0]
    assert "v2" in warnings[0]


def test_no_pending_upgrade_adds_no_warning_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """无升级过渡态 → 返回体不含 _warnings 键（零噪声）。"""
    out = _propose(monkeypatch, _FakeSession(binding=_FakeBinding(status="active")))
    assert "_warnings" not in out, out


def test_cross_project_binding_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """绑定不属于本项目 → 不产生警告（不越项目提示）。"""
    out = _propose(
        monkeypatch,
        _FakeSession(binding=_FakeBinding(project_id="p-other", status="upgrade_pending")),
    )
    assert "_warnings" not in out, out


def test_precheck_failure_does_not_block_propose(monkeypatch: pytest.MonkeyPatch) -> None:
    """预检自身异常（DB 故障等）→ 静默降级为主调用照常（预检是非关键路径）。"""

    class _BoomSession:
        def scalars(self, statement: Any) -> Any:
            raise RuntimeError("db down")

    out = _propose(monkeypatch, _BoomSession())
    assert out["status"] == "proposed"
    assert "_warnings" not in out


def test_propose_requires_action_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """action_key 缺失 → 400（参数校验先于预检）。"""
    from fde_api.integrations import service as binding_service

    monkeypatch.setattr(
        binding_service, "propose_binding_action",
        lambda **kwargs: {"status": "proposed"},
    )
    with pytest.raises(ControlServiceError) as missing:
        ontology_gateway.call_ontology_tool(
            cast(Session, _FakeSession(binding=_FakeBinding())),
            user=_User(),
            name="ontology_action_propose",
            arguments={"project_id": "p1", "binding_id": "b1"},
            execution_id="e1",
        )
    assert missing.value.code == "invalid_request"
