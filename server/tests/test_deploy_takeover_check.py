# -*- coding: utf-8 -*-
"""接管检查器测试（教训⑩机械闸化；脚本位于 scripts/deploy/，经 importlib 直载）。

覆盖：键名解析（CRLF/注释/散文剔除）／compose 插值变量四形态／树模式三查
（全绿零值泄漏／缺关键键 FAIL／example 差集 WARN 不拦／缺文件结构错）／
main 退出码 0/1/2／仓库权威钉（example 必载关键键＋事故键钉死在册）／
live 两查（僵尸挂载／容器 env 缺键／注入 runner，Windows-only 路径可注入）／
2026-12-03 补钉：Compose 预置变量豁免、注释行不算在位、Redis 主机名歧义探针
（跨栈服务别名：live 第三查）与仓库 compose 的 Redis 地址权威钉。
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

_SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts" / "deploy" / "takeover_check.py"
)
_spec = importlib.util.spec_from_file_location("deploy_takeover_check", _SCRIPT)
assert _spec is not None and _spec.loader is not None
takeover = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("deploy_takeover_check", takeover)
_spec.loader.exec_module(takeover)

_COMPOSE = (
    "services:\n"
    "  api:\n"
    "    environment:\n"
    "      FDE_DATABASE_URL: postgresql+psycopg://fde:${FDE_DB_PASSWORD:?FDE_DB_PASSWORD missing in .env}@db:5432/x\n"
    "      OTHER: ${FDE_OTHER_VAR:-fallback}\n"
    "      THIRD: ${FDE_THIRD_VAR-default}\n"
    "      FOURTH: ${FDE_FOURTH_VAR?required}\n"
)


def _server_env_text() -> str:
    return "".join(f"{k}=value-of-{k}\n" for k in takeover.CRITICAL_SERVER_KEYS)


def _make_tree(
    tmp_path: Path,
    *,
    root_env: str = "FDE_DB_PASSWORD=db-pass\nFDE_OTHER_VAR=x\nFDE_THIRD_VAR=y\nFDE_FOURTH_VAR=z\n",
    server_env: str | None = _server_env_text(),
    example: str | None = "",
    compose: str = _COMPOSE,
) -> Path:
    tree = tmp_path / "tree"
    (tree / "server").mkdir(parents=True)
    (tree / "compose.yaml").write_text(compose, encoding="utf-8")
    (tree / ".env").write_text(root_env, encoding="utf-8")
    if server_env is not None:
        (tree / "server" / ".env").write_text(server_env, encoding="utf-8")
    if example is not None:
        (tree / "server" / ".env.example").write_text(example, encoding="utf-8")
    return tree


# ---------------------------------------------------------------------------
# 纯函数
# ---------------------------------------------------------------------------


def test_parse_env_names_handles_crlf_comments_and_prose():
    text = (
        "KEY_A=value\r\n"
        "\r\n"
        "# 注释散文一行没有等号\r\n"
        "# KEY_B=commented-documented\r\n"
        "export KEY_C=exported\r\n"
        "# 说明: 这行散文里有等号 but 键名不合法 nope=bar\r\n"
    )
    assert takeover.parse_env_names(text) == ["KEY_A", "KEY_B", "KEY_C"]


def test_compose_var_names_covers_all_forms():
    text = (
        "a: ${V1}\n"
        "b: ${V2:-def}\n"
        "c: ${V3-def}\n"
        "d: ${V4:?missing}\n"
        "e: ${V5?required}\n"
        "f: ${V1}\n"
    )
    assert takeover.compose_var_names(text) == ["V1", "V2", "V3", "V4", "V5"]


# ---------------------------------------------------------------------------
# 树模式
# ---------------------------------------------------------------------------


def test_check_tree_all_green_and_never_leaks_values(tmp_path):
    tree = _make_tree(tmp_path, example="FDE_EXTRA_KEY=\n")
    lines = takeover.check_tree(tree)
    assert not any(line.startswith("[FAIL]") for line in lines)
    assert any(line.startswith("[OK]") for line in lines)
    blob = "\n".join(lines)
    assert "value-of-" not in blob and "db-pass" not in blob  # 键值永不打印


def test_check_tree_missing_critical_key_fails(tmp_path):
    env = _server_env_text().replace("FDE_AGENT_HOST_EGRESS_GATE_ENABLED=value-of-FDE_AGENT_HOST_EGRESS_GATE_ENABLED\n", "")
    tree = _make_tree(tmp_path, server_env=env)
    lines = takeover.check_tree(tree)
    fails = [line for line in lines if line.startswith("[FAIL]")]
    assert any("FDE_AGENT_HOST_EGRESS_GATE_ENABLED" in line for line in fails)


def test_check_tree_example_only_key_warns_but_passes(tmp_path):
    tree = _make_tree(tmp_path, example="# FDE_OPTIONAL_DOCUMENTED=\n")
    lines = takeover.check_tree(tree)
    assert any("[WARN]" in line and "FDE_OPTIONAL_DOCUMENTED" in line for line in lines)
    assert not any(line.startswith("[FAIL]") for line in lines)


def test_check_tree_compose_var_missing_fails(tmp_path):
    tree = _make_tree(tmp_path, root_env="FDE_DB_PASSWORD=x\n")
    lines = takeover.check_tree(tree)
    fails = "\n".join(line for line in lines if line.startswith("[FAIL]"))
    assert "FDE_OTHER_VAR" in fails and "FDE_FOURTH_VAR" in fails


def test_check_tree_missing_files_structural(tmp_path):
    lines = takeover.check_tree(tmp_path / "nowhere")
    assert all(line.startswith("[FAIL] 缺文件") for line in lines)


def test_main_exit_codes(tmp_path):
    tree = _make_tree(tmp_path)
    with mock.patch.object(sys, "argv", ["t", "--tree", str(tree)]):
        assert takeover.main() == 0
    with mock.patch.object(sys, "argv", ["t", "--tree", str(tmp_path / "nowhere")]):
        assert takeover.main() == 2
    bad = _make_tree(tmp_path / "b", server_env="FDE_JWT_SECRET=x\n")
    with mock.patch.object(sys, "argv", ["t", "--tree", str(bad)]):
        assert takeover.main() == 1


# ---------------------------------------------------------------------------
# 仓库权威钉
# ---------------------------------------------------------------------------


def test_critical_keys_documented_in_env_example():
    """权威链自洽：关键键必须全部在 server/.env.example 载名（含注释形态）。"""
    example = (
        Path(__file__).resolve().parents[2] / "server" / ".env.example"
    ).read_text(encoding="utf-8")
    documented = set(takeover.parse_env_names(example))
    for name in takeover.CRITICAL_SERVER_KEYS:
        assert name in documented, f"关键键未在 .env.example 载名: {name}"


def test_incident_keys_pinned_in_critical_list():
    """事故家族三发主角不得从关键键清单 shrink（⑦ 出站闸两键＋模型槽位）。"""
    for name in (
        "FDE_AGENT_HOST_EGRESS_GATE_ENABLED",
        "FDE_AGENT_HOST_EGRESS_ALLOWLIST",
        "FDE_DEEPSEEK_SIMULATION_EVALUATION_MODEL",
    ):
        assert name in takeover.CRITICAL_SERVER_KEYS


# ---------------------------------------------------------------------------
# live 两查（注入 runner，不触真 docker）
# ---------------------------------------------------------------------------


def _fake_runner(mount_source: str | None, env_text: str | None):
    mounts = json.dumps(
        [{"Destination": "/app/migrations", "Source": mount_source or ""}]
        if mount_source is not None
        else []
    )

    def runner(args: list[str]) -> str:
        if args[0] == "inspect":
            return mounts
        if args[0] == "exec":
            assert env_text is not None
            return env_text
        raise AssertionError(args)

    return runner


def test_live_green_when_mount_exists_and_env_full(tmp_path):
    real = tmp_path / "real-tree" / "server" / "migrations"
    real.mkdir(parents=True)
    lines = takeover.run_live_checks(
        "fde-workbench",
        "Ubuntu-24.04",
        _fake_runner(str(real), _server_env_text()),
    )
    assert not any(line.startswith("[FAIL]") for line in lines)
    assert any("[OK] migrations 挂载源在场" in line for line in lines)


def test_live_zombie_mount_detected(tmp_path):
    ghost = str(tmp_path / "deleted-tree" / "migrations")  # 不创建＝已删树
    lines = takeover.run_live_checks(
        "fde-workbench", "Ubuntu-24.04", _fake_runner(ghost, _server_env_text())
    )
    assert any("[FAIL] migrations 挂载源已不存在（僵尸挂载）" in line for line in lines)


def test_live_container_env_missing_key_fails(tmp_path):
    real = tmp_path / "t2" / "migrations"
    real.mkdir(parents=True)
    env_text = _server_env_text().replace("FDE_DEEPSEEK_SIMULATION_EVALUATION_MODEL=value-of-FDE_DEEPSEEK_SIMULATION_EVALUATION_MODEL\n", "")
    lines = takeover.run_live_checks(
        "fde-workbench", "Ubuntu-24.04", _fake_runner(str(real), env_text)
    )
    assert any("容器 env 缺关键键: FDE_DEEPSEEK_SIMULATION_EVALUATION_MODEL" in line for line in lines)


def test_live_api_container_unreachable_fails():
    def dead_runner(args: list[str]) -> str:
        raise RuntimeError("docker 命令失败（exit=1）: inspect")

    lines = takeover.run_live_checks("fde-workbench", "Ubuntu-24.04", dead_runner)
    assert any("[FAIL] live 检查不可用（api 容器 fde-workbench-api-1 无法检视）" in line for line in lines)


# ---------------------------------------------------------------------------
# 命令装配（Windows-only 路径显式传 platform，CI 可跑）
# ---------------------------------------------------------------------------


def test_build_docker_cmd_platform_injected():
    assert takeover.build_docker_cmd("Ubuntu-24.04", ["ps"], platform="win32") == [
        "wsl",
        "-d",
        "Ubuntu-24.04",
        "--",
        "docker",
        "ps",
    ]
    assert takeover.build_docker_cmd("Ubuntu-24.04", ["ps"], platform="linux") == [
        "docker",
        "ps",
    ]


def test_wsl_path_to_windows_translation():
    assert (
        takeover.wsl_path_to_windows("/mnt/d/test/tree/server/migrations", platform="win32")
        == "D:\\test\\tree\\server\\migrations"
    )
    # 非 /mnt 形态与非 Windows 平台原样返回
    assert takeover.wsl_path_to_windows("/var/lib/docker/x", platform="win32") == "/var/lib/docker/x"
    assert (
        takeover.wsl_path_to_windows("/mnt/d/test/tree", platform="linux")
        == "/mnt/d/test/tree"
    )


def test_live_mount_check_uses_translated_host_path():
    """Windows 宿主上挂载源须翻译后再查存在性（实弹冒烟抓到的盲区钉）。"""
    seen: list[str] = []

    def capturing_exists(path: str) -> bool:
        seen.append(path)
        return True

    lines = takeover.run_live_checks(
        "fde-workbench",
        "Ubuntu-24.04",
        _fake_runner("/mnt/d/deploy-tree/server/migrations", _server_env_text()),
        mount_exists=capturing_exists,
        platform="win32",
    )
    assert not any(line.startswith("[FAIL]") for line in lines)
    assert seen == ["D:\\deploy-tree\\server\\migrations"]


# ---------------------------------------------------------------------------
# 2026-12-03 补钉：Compose 预置变量豁免／注释行不算在位
# ---------------------------------------------------------------------------


def test_compose_var_names_skips_compose_predefined_vars():
    text = (
        "a: ${COMPOSE_PROJECT_NAME}\n"
        "b: ${FDE_DB_PASSWORD:?x}\n"
        "c: redis://${COMPOSE_PROJECT_NAME}-redis-1:6379/0\n"
    )
    assert takeover.compose_var_names(text) == ["FDE_DB_PASSWORD"]
    assert takeover.COMPOSE_PREDEFINED_VARS == frozenset({"COMPOSE_PROJECT_NAME"})


def test_check_tree_compose_project_name_needs_no_root_env(tmp_path):
    """compose 用 ${COMPOSE_PROJECT_NAME} 拼 Redis 容器名 ⇒ 根 .env 不必也不该有它。"""
    compose = _COMPOSE + "      FDE_REDIS_URL: redis://${COMPOSE_PROJECT_NAME}-redis-1:6379/0\n"
    tree = _make_tree(tmp_path, compose=compose)
    lines = takeover.check_tree(tree)
    assert not any(line.startswith("[FAIL]") for line in lines)
    assert any("compose 插值 4 变量" in line for line in lines)


def test_parse_active_env_names_ignores_commented_keys():
    text = "A=1\n# B=2\n   # C=3\nexport D=4\n散文没有等号的那行\n"
    assert takeover.parse_active_env_names(text) == ["A", "D"]
    # 交接清单语义不变：parse_env_names 仍认注释形态键名
    assert takeover.parse_env_names(text) == ["A", "B", "C", "D"]


def test_check_tree_commented_critical_key_fails(tmp_path):
    """关键键被注释掉＝丢键：不得被一行 `# KEY=` 满足（审计 P2 补钉）。"""
    env = _server_env_text().replace(
        "FDE_JWT_SECRET=value-of-FDE_JWT_SECRET\n", "# FDE_JWT_SECRET=commented-out\n"
    )
    lines = takeover.check_tree(_make_tree(tmp_path, server_env=env))
    fails = [line for line in lines if line.startswith("[FAIL]")]
    assert any("FDE_JWT_SECRET" in line and "只认未注释行" in line for line in fails)
    assert "commented-out" not in "\n".join(lines)  # 键值永不打印


def test_check_tree_commented_interpolation_var_fails(tmp_path):
    root_env = "FDE_DB_PASSWORD=x\n# FDE_OTHER_VAR=x\nFDE_THIRD_VAR=y\nFDE_FOURTH_VAR=z\n"
    lines = takeover.check_tree(_make_tree(tmp_path, root_env=root_env))
    fails = "\n".join(line for line in lines if line.startswith("[FAIL]"))
    assert "FDE_OTHER_VAR" in fails and "只认未注释行" in fails


def test_compose_redis_url_uses_project_unique_container_name():
    """仓库 compose 权威钉：FDE_REDIS_URL 必须用「本栈项目名」前缀的容器名。

    回退成服务别名 ``redis`` ＝ 两套 compose 栈共网时 DNS 轮询到对方栈的 Redis
    （2026-11-14 本机、2026-12-03 远端两度实发）。容器名假设的前提——redis 服务
    不得自定义 container_name——同钉。
    """
    compose = (_SCRIPT.parents[2] / "compose.yaml").read_text(encoding="utf-8")
    redis_lines = [line for line in compose.splitlines() if "FDE_REDIS_URL:" in line]
    assert len(redis_lines) == 3  # api / worker / scheduler
    for line in redis_lines:
        assert "redis://${COMPOSE_PROJECT_NAME}-redis-1:6379/0" in line
        assert "redis://redis:" not in line
    redis_block = compose[compose.index("\n  redis:") : compose.index("\n  api:")]
    assert "container_name" not in redis_block


# ---------------------------------------------------------------------------
# live 第三查：Redis 主机名歧义探针（注入 runner，不触真 docker）
# ---------------------------------------------------------------------------

_MOUNTS_OK = json.dumps(
    [{"Destination": "/app/migrations", "Source": "/srv/tree/server/migrations"}]
)
_REDIS_URL_WITH_SECRET = "redis://:url-secret-pass@redis:6379/0"


def _alias_runner(
    *,
    resolved: str | None,
    own_networks: str | None,
    with_redis_url: bool = True,
):
    """假 docker：inspect api→挂载；inspect <project>-redis-1→网络地址（None＝容器不可查）；
    exec printenv→env；exec python -c 解析探针→resolved（None＝命令失败）。调用全记录。"""
    calls: list[list[str]] = []

    def runner(args: list[str]) -> str:
        calls.append(list(args))
        if args[0] == "inspect":
            if args[1].endswith("-redis-1"):
                if own_networks is None:
                    raise RuntimeError("docker 命令失败（exit=1）: inspect")
                return own_networks
            return _MOUNTS_OK
        if args[0] == "exec" and "printenv" in args:
            env_text = _server_env_text()
            if with_redis_url:
                env_text += f"{takeover.REDIS_URL_KEY}={_REDIS_URL_WITH_SECRET}\n"
            return env_text
        if args[0] == "exec" and "python" in args:
            if resolved is None:
                raise RuntimeError("docker 命令失败（exit=1）: exec")
            return resolved
        raise AssertionError(args)

    runner.calls = calls  # type: ignore[attr-defined]
    return runner


def _run_alias(project: str, runner) -> list[str]:
    """跑 live 检查；假挂载源不在磁盘上，僵尸挂载判定统一放行（本组只验别名探针）。"""
    return takeover.run_live_checks(project, "Ubuntu-24.04", runner, mount_exists=lambda _path: True)


def test_redis_host_from_env_returns_host_and_port_only():
    assert takeover.redis_host_from_env(f"FDE_REDIS_URL={_REDIS_URL_WITH_SECRET}\n") == ("redis", 6379)
    assert takeover.redis_host_from_env("FDE_REDIS_URL=redis://fde-diag-redis-1:6380/2\n") == (
        "fde-diag-redis-1",
        6380,
    )
    assert takeover.redis_host_from_env("OTHER=1\n") is None
    assert takeover.redis_host_from_env("FDE_REDIS_URL=redis://:6379/0\n") is None  # 无主机名
    assert takeover.redis_host_from_env("FDE_REDIS_URL=redis://h:notaport/0\n") is None


def test_parse_resolved_ips_and_network_ips():
    assert takeover.parse_resolved_ips(
        "172.21.0.7\n172.21.0.3\nnoise\n\n172.21.0.3\n"
    ) == ["172.21.0.3", "172.21.0.7"]
    assert takeover.parse_resolved_ips("FDE_JWT_SECRET=value-of-FDE_JWT_SECRET\n") == []
    assert takeover.parse_network_ips(
        json.dumps({"net": {"IPAddress": "172.21.0.3"}})
    ) == {"172.21.0.3"}
    assert takeover.parse_network_ips(_MOUNTS_OK) is None  # 不是对象
    assert takeover.parse_network_ips('{"truncated') is None  # JSON 行被截断 → 静默降级 None
    assert takeover.parse_network_ips("") is None


def test_live_redis_alias_cross_stack_fails_without_leaking_url_secret():
    """远端实发形态：主机名 redis 在 api 容器内解析到两套栈的 Redis。"""
    runner = _alias_runner(
        resolved="172.21.0.3\n172.21.0.7\n",
        own_networks=json.dumps({"automation_qiflow-net": {"IPAddress": "172.21.0.3"}}),
    )
    lines = _run_alias("fde-workbench-demo", runner)
    fails = [line for line in lines if line.startswith("[FAIL]")]
    assert any(
        "跨栈服务别名歧义" in line and "['172.21.0.7']" in line and "fde-workbench-demo-redis-1" in line
        for line in fails
    )
    assert not any("Redis 主机名" in line and line.startswith("[OK]") for line in lines)
    blob = "\n".join(lines)
    assert "url-secret-pass" not in blob  # URL 口令永不回显
    probe = next(c for c in runner.calls if "python" in c)
    assert probe[-2:] == ["redis", "6379"]  # 主机名与端口作独立 argv，不经 shell
    assert takeover._RESOLVE_SNIPPET in probe


def test_live_redis_alias_own_container_on_two_networks_ok():
    """本栈 redis 挂两张网时解析出两个地址也只属它自己——按容器归属判，不按地址个数。"""
    runner = _alias_runner(
        resolved="172.21.0.7\n172.22.0.3\n",
        own_networks=json.dumps({"a": {"IPAddress": "172.21.0.7"}, "b": {"IPAddress": "172.22.0.3"}}),
    )
    lines = _run_alias("fde-diag", runner)
    assert not any(line.startswith("[FAIL]") for line in lines)
    assert any(
        "[OK] Redis 主机名 redis 仅解析到本栈 Redis 容器 fde-diag-redis-1" in line
        for line in lines
    )


def test_live_redis_probe_degrades_to_warn_when_unavailable():
    runner = _alias_runner(resolved=None, own_networks=None)
    lines = _run_alias("fde-workbench", runner)
    assert any("[WARN] Redis 主机名歧义探针不可用" in line for line in lines)
    assert not any(line.startswith("[FAIL]") for line in lines)


def test_live_without_redis_url_warns_and_skips_probe():
    runner = _alias_runner(resolved="172.21.0.3\n", own_networks=None, with_redis_url=False)
    lines = _run_alias("fde-workbench", runner)
    assert any("[WARN] 容器 env 无 FDE_REDIS_URL 或不可解析" in line for line in lines)
    assert not any("python" in c for c in runner.calls)


def test_live_redis_host_unresolvable_fails():
    runner = _alias_runner(resolved="", own_networks=None)
    lines = _run_alias("fde-workbench", runner)
    assert any("[FAIL] Redis 主机名 redis 在 api 容器内无法解析" in line for line in lines)


def test_live_redis_own_container_unknown_and_multi_address_fails():
    """本栈 redis 容器查不到＋主机名解析出多个地址 ⇒ 无法归属，如实 FAIL。"""
    runner = _alias_runner(resolved="172.21.0.3\n172.21.0.7\n", own_networks=None)
    lines = _run_alias("fde-workbench", runner)
    assert any("无法归属本栈 Redis 容器" in line for line in lines if line.startswith("[FAIL]"))


def test_live_redis_own_container_unknown_and_single_address_warns():
    runner = _alias_runner(resolved="172.21.0.3\n", own_networks=None)
    lines = _run_alias("fde-workbench", runner)
    assert any(line.startswith("[WARN] 无法确定本栈 Redis 容器") for line in lines)
    assert not any(line.startswith("[FAIL]") for line in lines)
