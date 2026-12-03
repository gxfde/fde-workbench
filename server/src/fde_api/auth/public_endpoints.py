"""公网（免鉴权）端点单一登记与全局鉴权兜底守卫（M-5.3，三仓审计 R1）。

审计 §二 M-5.3：``app.py`` 无全局鉴权钩子，鉴权完全依赖每路由 ``@require_auth``
装饰——新路由漏装饰即**公开**（结构性风险）。本模块做两件事：

1. ``MARKER_ATTR``：由 ``auth.decorators.require_auth`` 在包裹视图时打标
   （``require_role``/``require_minimum_role`` 内部经 ``require_auth`` 包裹，同享标记）；
2. ``unauthenticated_endpoints(app)``：遍历 ``url_map``，返回**既无鉴权标记、
   又不在下方白名单**的端点清单——守卫测试（``test_audit_m53_auth_guard``）
   断言该清单为空；新增路由漏装饰即 CI 转红。

白名单纪律：只收「**设计上就是公网面**」的端点，逐条带理由；任何新公网面
必须先在此登记（含理由）才能过闸——这是把「漏装饰即公开」从隐式风险变成
显式评审点。
"""

from __future__ import annotations

import re

from flask import Flask

MARKER_ATTR: str = "_fde_auth_required"  # 显式 str 注解：避免 mypy 字面量特检 setattr

# 公网面白名单：(method, path, 理由) —— path 动态段按 <...> 归一后全等匹配。
# 每条必须附**已核验的保护机制**；登记即评审点（新增公网面 = 改本表 + PR 评审）。
# 注：eng 工程台（require_eng）与 bridge（require_bridge_token）是带鉴权的
# 装饰器家族，已打 MARKER_ATTR 标记（2026-12-03 M-5.3），不入本表。
PUBLIC_ENDPOINTS: tuple[tuple[str, str, str], ...] = (
    # 健康探针（负载均衡/容器编排探活；只回布尔与版本，无敏感信息）
    ("GET", "/api/v1/health/live", "存活探针（容器编排探活）"),
    ("GET", "/api/v1/health/ready", "就绪探针（DB/Redis 连通布尔）"),
    # 登录/令牌（认证本体）
    ("POST", "/api/v1/auth/login", "登录（口令校验 + 登录限流）"),
    ("POST", "/api/v1/auth/refresh", "刷新令牌（refresh token 校验）"),
    ("POST", "/api/v1/auth/logout", "登出（refresh token 撤销）"),
    ("POST", "/api/v1/auth/verify-password", "密码校验（CR-047 限流；本身是鉴权原语）"),
    # 注册面（公网免注册写面；FDE_REGISTRATION_ENABLED 默认 False 关闭时 404；
    # 邮箱验证令牌只存 sha256；2026-12-03 生产已按拍板「注册即活」开闸）
    ("POST", "/api/v1/auth/register/<entry>", "四入口统一注册（部署闸三条件）"),
    ("POST", "/api/v1/auth/register/enterprise/legacy", "G6 legacy 收拢委托入口（同部署闸）"),
    ("POST", "/api/v1/commercial/enterprise-registrations", "G6 企业注册主入口（同部署闸三条件）"),
    ("POST", "/api/v1/auth/registrations/verify", "邮箱验证（一次性令牌→sha256 指纹）"),
    ("POST", "/api/v1/auth/registrations/resend", "重发验证邮件（60s 冷却）"),
    ("GET", "/api/v1/auth/register/status", "注册状态查询（邮箱 + 令牌指纹）"),
    ("GET", "/api/v1/auth/registrations/entries", "注册入口元数据（闭集枚举，无个人数据）"),
    # 诊断工具线（公网免注册写面；FDE_DIAGNOSTICS_ENABLED 默认 False 关闭时
    # 404；匿名令牌 X-Diagnostic-Token 头鉴权，只存 sha256）
    ("POST", "/api/v1/diagnostics/sessions", "匿名诊断创建（配额 fail-closed）"),
    ("GET", "/api/v1/diagnostics/session", "匿名诊断读面（X-Diagnostic-Token 头）"),
    ("POST", "/api/v1/diagnostics/session/assessment", "首屏测算（匿名令牌头）"),
    ("POST", "/api/v1/diagnostics/session/answers", "完整问卷（匿名令牌头）"),
    ("POST", "/api/v1/diagnostics/session/lead", "留资（匿名令牌头 + consent 硬闸）"),
    ("POST", "/api/v1/diagnostics/session/report", "生成报告（匿名令牌头）"),
    ("POST", "/api/v1/diagnostics/session/share", "生成分享链接（匿名令牌头，明文只此一次）"),
    ("GET", "/api/v1/diagnostics/share/<share_token>", "分享读面（一次性分享令牌）"),
    ("GET", "/api/v1/diagnostics/questionnaire", "问卷定义读面（公开题目内容）"),
    # 工程台静态壳（自包含 HTML，零数据；eng 未启用 403；数据 API 全带
    # require_eng 令牌并打鉴权标记）
    ("GET", "/eng/console", "工程台静态壳页（无数据，令牌经 fragment 注入）"),
    # 宿主机器面（inline 校验 X-Host-Poll-Token + run 级 host_token_hash 绑定，
    # N1 leg3/H4 安全设计；未配置令牌 403 fail-closed）
    ("GET", "/api/v1/agents/host/status", "宿主轮询探测（X-Host-Poll-Token）"),
    ("POST", "/api/v1/agents/host/claim", "宿主领取 run（X-Host-Poll-Token）"),
    ("POST", "/api/v1/agents/host/runs/<run_id>/receipt", "宿主回执（令牌 + host_token_hash 绑定）"),
    ("GET", "/api/v1/agents/host/runs/<run_id>/context", "宿主取上下文（令牌 + host_token_hash 绑定）"),
    # 桥采集 ingest 之外的读态面（snapshot 提交走 require_bridge_token 标记面）
    # DSH 内部机器面（inline verify_service_token，Bearer 服务令牌）
    ("GET", "/api/v1/internal/dsh/executions/<run_id>/knowledge", "DSH 知识读取（服务令牌）"),
    ("GET", "/api/v1/internal/dsh/approvals/<approval_id>", "DSH 审批状态（服务令牌）"),
    ("POST", "/api/v1/internal/dsh/executions/<run_id>/events", "DSH 事件上报（服务令牌）"),
    ("POST", "/api/v1/internal/dsh/executions/<run_id>/approvals", "DSH 审批提交（服务令牌）"),
    ("POST", "/api/v1/internal/dsh/approvals/<approval_id>/execute", "DSH 审批执行（服务令牌）"),
    # clawbot 网关（inline verify_gateway_token，配置态令牌常时比较；未配置 403）
    ("POST", "/api/v1/internal/clawbot/events", "clawbot 事件（网关令牌）"),
    ("POST", "/api/v1/internal/clawbot/bindings/complete", "clawbot 绑定完成（网关令牌）"),
    # MCP 网关（jsonrpc 面；_identity 按 mcp token 判定，未带令牌即 -32001 错）
    ("POST", "/api/v1/internal/ai/mcp", "MCP 网关（mcp token 鉴权）"),
    # AWS SNS 机器回调（SES 关闭时 403 mailing_disabled；机器语义面）
    ("POST", "/api/v1/mailing/sns/events", "SNS 回调（机器语义；关闭 403）"),
    # 微信回调（签名校验）
    ("POST", "/api/v1/weixin/hook", "微信消息回调（签名校验）"),
)

# 前缀匹配面：路径含动态签名段，整体前缀白名单（HMAC 签名即鉴权）。
PUBLIC_PATH_PREFIXES: tuple[tuple[str, str, str], ...] = (
    ("GET", "/api/v1/local-storage/download", "本地对象存储签名 URL 读面"),
    ("PUT", "/api/v1/local-storage/multipart/", "本地对象存储分片上传（签名 URL）"),
)


def _normalize(rule: str) -> str:
    """Flask 动态段 <converter:name> 归一为 <>，使白名单只关心结构。"""
    return re.sub(r"<[^>]+>", "<>", rule)


def unauthenticated_endpoints(app: Flask) -> list[str]:
    """返回漏装饰且不在白名单的「METHOD PATH」清单——守卫测试断言为空。"""
    leaked: list[str] = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        view = app.view_functions.get(rule.endpoint)
        if view is not None and getattr(view, MARKER_ATTR, False):
            continue
        methods = sorted(m for m in (rule.methods or set()) if m not in {"HEAD", "OPTIONS"})
        for method in methods:
            exact = any(
                m == method and _normalize(rule.rule) == _normalize(pattern)
                for m, pattern, _ in PUBLIC_ENDPOINTS
            )
            prefix = any(
                m == method and rule.rule.startswith(prefix)
                for m, prefix, _ in PUBLIC_PATH_PREFIXES
            )
            if not exact and not prefix:
                leaked.append(f"{method} {rule.rule}")
    return sorted(leaked)
