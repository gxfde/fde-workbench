r"""B1 人工首片试点走查·备件预检与造蜂器（活体；写面仅 seed 子命令；可重复执行）。

**性质**：只备件不代办（M3 D-6 纪律）——账号定名、密码分发、场次与执行时机
归蔡工（手册 `docs/ecosystem-v1/m3/02-human-pilot-walkthrough-kit.md`）。本脚本
把手册 §3 前置（走查账号＋演练造蜂）做成可一键执行的备件；**执行须蔡工授权**。

**子命令**：

    python scripts/verify/verify_pilot_walkthrough_prep.py preflight \
        [--admin-token T | --username admin --password P] \
        [--expect-usernames b1.partner,b1.deliverer]

    python scripts/verify/verify_pilot_walkthrough_prep.py seed-accounts \
        --partner-username b1.partner --deliverer-username b1.deliverer \
        [--account-password P]   # 不传则 stdin 读一行（两账号共用临时密码）

    python scripts/verify/verify_pilot_walkthrough_prep.py seed-drill \
        --deliverer-username b1.deliverer --deliverer-password P \
        [--rounds 1] [--admin-token T | --username admin --password P]

- `seed-accounts`：建两个走查账号——伙伴位 `viewer`、交付位 `fde_engineer`
  （admin 位＝蔡工本人，**不代建**）。账号走既有 `POST /api/v1/users`（admin 面）。
- `seed-drill`：每轮新建独立项目走商业前置链（立项 FDE_DISPATCH → 机会主体 →
  方案 → 报价 → 成交回填 → claims×11 → 对外签字件）→ 建 **1 个 drill 包**
  （`data_origin="drill"`，声明义务在造蜂方）→ publish + offer 给交付位账号 →
  **停止不接单**（接单是手册 §3 步骤 5，留给走查真人）。每轮互不影响、可重复。

**临期组说明（诚实边界）**：assign 响应窗创建时固定
（`DISPATCH_CONSTANTS["response_window_hours"]`＝24h，创建 API 不开放覆写），
offer deadline = offered_at + 窗口 ⇒ **API 面无法当场造「临期」**。临期组素材
＝**走查前一日跑一轮 `seed-drill`**（次日 22h+ 自然落「临期待响应」组），
走查当天再跑一轮作「待响应」组；「已超时」组由 24h 后自然呈现。

**边界**：全程合成代号（`B1走查·演练·代号N`）；零真实客户资料；零发信、
零扣费、零签约、零售卖闸变更；finalize 走非首单分支（本库「工作室首单」
语义已被贯通验证消耗，与 `verify_order_to_delivery_e2e.py` 同库同语义）。
商业前置链与造蜂载荷**复用贯通验证脚本的常量与 HTTP 辅助**（单一真身防漂移）。
"""
from __future__ import annotations

import argparse
import sys
import urllib.error
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "verify"))

from verify_order_to_delivery_e2e import (  # noqa: E402  （同仓 verify 家族复用）
    CLAIM_FIELDS,
    DEFAULT_BASE_URL,
    FINAL_AMOUNT,
    call,
    data_of,
    login,
    whoami,
)

ENTERPRISE_CODE = "B1走查·演练·代号{}"  # 每轮一号：甲/乙/丙…（纯代号，零真实资料）
PARTNER_ROLE = "viewer"  # 伙伴申请是「登录即可」的当事人自证语义（手册 §3 步骤 1）
DELIVERER_ROLE = "fde_engineer"  # 接单须 role ≥ fde_engineer（E2E 先例同尺）


def _password_stdin(label: str) -> str:
    if sys.stdin.isatty():
        import getpass

        return getpass.getpass(f"{label}：")
    return sys.stdin.readline().rstrip("\r\n")


def _step(no: int, name: str, ok: bool, detail: str = "", *, skipped: bool = False) -> bool:
    tag = "SKIP" if skipped else ("PASS" if ok else "FAIL")
    print(f"P{no:02d} [{tag}] {name}" + (f"  — {detail}" if detail else ""), flush=True)
    return ok or skipped


def _resolve_admin_token(args: argparse.Namespace) -> str:
    if args.admin_token:
        return args.admin_token
    password = args.password or _password_stdin(f"{args.username} 的密码（stdin）")
    if not password:
        raise SystemExit("未提供密码（或改用 --admin-token）。")
    return login(args.base_url, args.username, password, device_label="verify-pilot-prep")


def preflight(args: argparse.Namespace) -> None:
    """只读预检：ready/live／注册闸 404／售卖闸 closed／模板种子／账号在位。"""
    no = 0
    ok = True
    try:
        status, _ = call("GET", "/api/v1/health/ready", base_url=args.base_url)
    except (urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise SystemExit(f"活体不可达（{args.base_url}）：{reason}——先确认主栈 api 容器 healthy。") from None
    ok &= _step(no := no + 1, "ready 200", status == 200, f"http={status}")
    status, _ = call("GET", "/api/v1/health/live", base_url=args.base_url)
    ok &= _step(no := no + 1, "live 200", status == 200, f"http={status}")
    status, _ = call("POST", "/api/v1/registration/enterprise", body={},
                     base_url=args.base_url)
    ok &= _step(no := no + 1, "注册闸维持 404（闸关，不确认面存在）", status == 404,
                f"http={status}")
    status, data = data_of(call("GET", "/api/v1/commercial/regional-partner-tiers",
                                base_url=args.base_url))
    tiers = data if isinstance(data, list) else (data or {}).get("items") or []
    closed = all((t or {}).get("sale_gate_status") == "closed" for t in tiers) if tiers else False
    ok &= _step(no := no + 1, "区域售卖闸全档 closed（闸相关步骤只走查看面）",
                status == 200 and closed, f"tiers={len(tiers)}")
    status, data = data_of(call("GET", "/api/v1/document-templates", base_url=args.base_url))
    items = (data or {}).get("items") or []
    published = [i for i in items if (i.get("latest_published_version_number") or 0) >= 1]
    ok &= _step(no := no + 1, "文档模板种子在场（否则先跑 seed-document-templates）",
                status == 200 and len(published) >= 1,
                f"templates={len(items)} published≥v1={len(published)}")

    expected = [u.strip() for u in (args.expect_usernames or "").split(",") if u.strip()]
    if expected:
        token = _resolve_admin_token(args)
        found: set[str] = set()
        for page in range(1, 11):
            status, data = data_of(call(
                "GET", f"/api/v1/users?page={page}&page_size=50", token,
                base_url=args.base_url))
            rows = (data or {}).get("items") or []
            found |= {r.get("username") for r in rows if r.get("username")}
            if len(rows) < 50:
                break
        missing = sorted(set(expected) - found)
        ok &= _step(no := no + 1, "走查账号在位核对", not missing,
                    "全部在位" if not missing else f"缺席：{','.join(missing)}（先跑 seed-accounts）")
    print("PREFLIGHT_" + ("OK" if ok else "HAS_FAILURE"))


def seed_accounts(args: argparse.Namespace) -> None:
    """建两个走查账号（admin 面既有端点）；admin 位＝蔡工本人不代建。"""
    token = _resolve_admin_token(args)
    password = args.account_password or _password_stdin("两账号共用临时密码（stdin）")
    if not password:
        raise SystemExit("未提供临时密码。")
    no = 0
    ok = True
    for username, display, role, label in (
        (args.partner_username, args.partner_display, PARTNER_ROLE, "伙伴位"),
        (args.deliverer_username, args.deliverer_display, DELIVERER_ROLE, "交付位"),
    ):
        status, payload = call("POST", "/api/v1/users", token, {
            "username": username, "display_name": display, "role": role,
            "temporary_password": password,
        }, base_url=args.base_url)
        code = ((payload or {}).get("error") or {}).get("code")
        detail = f"role={role}"
        if status not in (200, 201):
            detail += f" http={status} code={code}（已存在？去用户管理页核对后可跳过本账号）"
        ok &= _step(no := no + 1, f"建走查账号·{label}（{username}）",
                    status in (200, 201), detail)
    print("提示：临时密码首登须改密；密码分发归蔡工（只备件不代办）。")
    print("SEED_ACCOUNTS_" + ("OK" if ok else "HAS_FAILURE"))


def seed_drill(args: argparse.Namespace) -> None:
    """每轮：独立项目前置链 → drill 包 → publish+offer（不接单）。"""
    admin_token = _resolve_admin_token(args)
    admin_id = whoami(args.base_url, admin_token)
    if not admin_id:
        raise SystemExit("平台侧身份回读失败（token 无效或过期？）。")
    deliv_token = login(args.base_url, args.deliverer_username, args.deliverer_password,
                        device_label="verify-pilot-prep-deliverer")
    deliverer_id = whoami(args.base_url, deliv_token)
    if not deliverer_id:
        raise SystemExit("交付位账号登录失败（先跑 seed-accounts？）。")

    today = date.today().isoformat()
    no = 0
    ok = True
    for round_no in range(1, args.rounds + 1):
        prefix = f"轮{round_no}"
        status, data = data_of(call("GET", "/api/v1/industry-templates", admin_token,
                                    base_url=args.base_url))
        rows = ((data or {}).get("items") if isinstance(data, dict) else data) or []
        tpl_version_id = None
        for row in rows:
            if row.get("status") != "published":
                continue
            keys = {m.get("module_key") for m in (row.get("modules") or [])}
            if {"sop_presale", "sop_delivery", "sop_post_delivery"} <= keys:
                tpl_version_id = row.get("id") or row.get("version_id")
                break
        ok &= _step(no := no + 1, f"{prefix} published 行业模板（含 SOP 三模块）",
                    bool(tpl_version_id), f"version={tpl_version_id}")

        code = ENTERPRISE_CODE.format("甲乙丙丁戊己庚辛"[round_no - 1])
        status, data = data_of(call("POST", "/api/v1/projects", admin_token, {
            "name": f"B1走查造蜂-{prefix}",
            "enterprise_code": code,
            "business_line": "FDE_DISPATCH",
            "planned_start_date": today,
            "leader_user_id": admin_id,
            "template_version_id": tpl_version_id,
            "module_keys": ["sop_presale", "sop_delivery", "sop_post_delivery"],
            "creation_source": "template",
            "background": "B1 人工首片走查演练造蜂（合成代号，非真实客户）",
        }, base_url=args.base_url))
        pid, pv = (data or {}).get("id"), (data or {}).get("version")
        ok &= _step(no := no + 1, f"{prefix} 立项（FDE_DISPATCH，{code}）",
                    status == 201 and bool(pid), f"project={pid}")

        status, data = data_of(call(
            "POST", f"/api/v1/projects/{pid}/research/subjects", admin_token, {
                "version": pv, "subject_type": "opportunity",
                "subject_key": f"b1_walk_opp_{round_no:02d}",
                "name": f"B1走查机会主体-{prefix}", "description": "合成（供方案关联）",
            }, base_url=args.base_url))
        opp_id = (data or {}).get("id")
        ok &= _step(no := no + 1, f"{prefix} 机会主体落库", status == 201 and bool(opp_id), "")

        status, data = data_of(call("POST", f"/api/v1/projects/{pid}/solutions", admin_token, {
            "name": f"B1走查交付方案-{prefix}", "opportunity_ids": [opp_id],
            "design_markdown": "# 设计\nB1 走查演练合成方案。",
            "deliverables": "验收单", "acceptance_criteria": "走查演练标准",
            "business_category": "生产部署",
        }, base_url=args.base_url))
        sid = (data or {}).get("id")
        ok &= _step(no := no + 1, f"{prefix} 方案落库", status == 201 and bool(sid), "")

        status, data = data_of(call("POST", f"/api/v1/projects/{pid}/quotes", admin_token,
                                    {"preset": "first_order_defaults"},
                                    base_url=args.base_url))
        quote_id, quote_key = (data or {}).get("id"), (data or {}).get("quote_key")
        ok &= _step(no := no + 1, f"{prefix} 报价落库", status == 201 and bool(quote_id),
                    f"key={quote_key}")

        status, data = data_of(call(
            "POST", f"/api/v1/projects/{pid}/quotes/{quote_key}/finalize", admin_token,
            {"final_amount": FINAL_AMOUNT}, base_url=args.base_url))
        already = status == 200
        ok &= _step(no := no + 1, f"{prefix} 成交回填 finalize",
                    status == 200 and ((data or {}).get("status") == "finalized"),
                    f"http={status}" + ("（非首单库直接成交）" if already else ""))

        done = 0
        for field in CLAIM_FIELDS:
            status, _ = data_of(call(
                "POST", f"/api/v1/projects/{pid}/quotes/{quote_key}/claims", admin_token,
                {"field": field, "claim_status": "accepted"}, base_url=args.base_url))
            if status == 200:
                done += 1
        ok &= _step(no := no + 1, f"{prefix} claims ×11 → accepted", done == 11,
                    f"accepted={done}/11")

        status, data = data_of(call("POST", f"/api/v1/projects/{pid}/quotes/{quote_key}/offer",
                                    admin_token, base_url=args.base_url))
        ok &= _step(no := no + 1, f"{prefix} 对外签字件放行",
                    status == 200 and (data or {}).get("external") is True, "")

        status, data = data_of(call("POST", "/api/v1/dispatch/packages", admin_token, {
            "solution_id": sid, "quote_id": quote_id, "dispatch_mode": "assign",
            "onsite_required": True, "onsite_visits": 2,
            "data_origin": "drill",  # 声明义务在造蜂方（M2 验收第 9 条）
        }, base_url=args.base_url))
        pkg_id = (data or {}).get("id")
        ok &= _step(no := no + 1, f"{prefix} drill 交付包建包",
                    status == 201 and bool(pkg_id),
                    f"code={(data or {}).get('package_code')} origin=drill")

        status, data = data_of(call(
            "POST", f"/api/v1/dispatch/packages/{pkg_id}/publish", admin_token, {
                "candidate_user_ids": [deliverer_id], "difficulty": "medium",
            }, base_url=args.base_url))
        ok &= _step(no := no + 1, f"{prefix} 发布（published）",
                    status == 200 and (data or {}).get("dispatch_status") == "published", "")

        status, payload = call("POST", f"/api/v1/dispatch/packages/{pkg_id}/offers",
                               admin_token, {"candidate_user_ids": [deliverer_id]},
                               base_url=args.base_url)
        offers = (payload or {}).get("data") or []
        offer_id = offers[0].get("offer_id") if offers else None
        ok &= _step(no := no + 1, f"{prefix} 指派 offer（assign）",
                    status == 201 and bool(offer_id), f"offer={offer_id}")

        status, data = data_of(call("GET", "/api/v1/dispatch/offers/mine", deliv_token,
                                    base_url=args.base_url))
        mine = [o for o in (data or []) if o.get("offer_id") == offer_id]
        ok &= _step(no := no + 1, f"{prefix} 交付位收件箱可见（不接单，留步骤 5 给真人）",
                    status == 200 and len(mine) == 1,
                    f"status={mine[0].get('status') if mine else '-'}")
    print("提示：本轮 offer 为「待响应」组素材；「临期待响应」组＝走查前一日跑的"
          "轮次自然呈现（24h 窗）；「已超时」组 24h 后自然呈现。")
    print("SEED_DRILL_" + ("OK" if ok else "HAS_FAILURE"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("preflight", "seed-accounts", "seed-drill"))
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--username", default="admin", help="平台侧账号（默认 admin）")
    parser.add_argument("--password", help="平台侧密码；不传则 stdin 读一行")
    parser.add_argument("--admin-token", help="平台侧 access_token（免密；15 分钟有效）")
    parser.add_argument("--expect-usernames",
                        help="preflight 专用：逗号分隔待核对用户名（须 admin 凭证）")
    parser.add_argument("--partner-username", help="seed-accounts：伙伴位用户名（蔡工定名）")
    parser.add_argument("--partner-display", default="B1走查·伙伴位", help="伙伴位显示名")
    parser.add_argument("--deliverer-username", help="seed-accounts/seed-drill：交付位用户名")
    parser.add_argument("--deliverer-display", default="B1走查·交付位", help="交付位显示名")
    parser.add_argument("--account-password", help="seed-accounts：两账号共用临时密码；缺省 stdin")
    parser.add_argument("--deliverer-password", help="seed-drill：交付位密码（或先用 token 登录取 id）")
    parser.add_argument("--rounds", type=int, default=1, help="seed-drill 轮数（默认 1）")
    args = parser.parse_args()

    if args.command == "preflight":
        preflight(args)
    elif args.command == "seed-accounts":
        if not args.partner_username or not args.deliverer_username:
            raise SystemExit("seed-accounts 须 --partner-username 与 --deliverer-username（蔡工定名）。")
        seed_accounts(args)
    else:
        if not args.deliverer_username:
            raise SystemExit("seed-drill 须 --deliverer-username。")
        if not args.deliverer_password:
            args.deliverer_password = _password_stdin(
                f"{args.deliverer_username} 的密码（stdin）")
        if not args.deliverer_password:
            raise SystemExit("未提供交付位密码。")
        seed_drill(args)


if __name__ == "__main__":
    main()
