// @vitest-environment jsdom

import "@testing-library/jest-dom/vitest"

import React from "react"
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { App } from "../../src/renderer/src/App"
import { bridge, installBridge, ok } from "./test-utils"

beforeEach(() => {
  location.hash = "#try"
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  location.hash = ""
})

describe("免登录公开面：角色体验中心（仿真沙盘改造 goal-trydemo）", () => {
  it("未登录可达、零网络请求，展示创业者沙盘与 ADR-011 标准单口径", async () => {
    const apiRequest = vi.fn()
    installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    expect(await screen.findByRole("heading", { name: "先体验再注册，3 分钟看懂怎么用" })).toBeVisible()
    expect(screen.getByRole("tab", { name: "我是企业主（找服务商）" })).toBeVisible()
    expect(screen.getByRole("tab", { name: "我是创业者（拉单）" })).toBeVisible()
    expect(screen.getByRole("tab", { name: "我是交付者（接单）" })).toBeVisible()
    expect(screen.getByRole("tab", { name: "我是区域合作商（市代/省代）" })).toBeVisible()
    expect(screen.getByRole("link", { name: "返回官网" })).toHaveAttribute("href", "https://fde18.com/")

    // 步骤条在场（5 步向导）
    expect(screen.getByText("报备商机")).toBeVisible()
    expect(screen.getByText("受理与保护期")).toBeVisible()
    expect(screen.getByText("确权流转")).toBeVisible()
    expect(screen.getByText("收益测算")).toBeVisible()
    expect(screen.getByText("注册转化")).toBeVisible()

    // 破冰工具箱（原体验页转化钩子保留）
    expect(screen.getByRole("link", { name: "查看示范体检报告" })).toHaveAttribute("href", "#diagnostics/sample")
    expect(screen.getByRole("link", { name: "打开傻瓜式痛点问卷" })).toHaveAttribute(
      "href",
      "https://diag.fde18.com/#diagnostics",
    )

    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("创业者沙盘可走完 5 步：报备 → 确权 → 分账测算 → 带草稿去注册", async () => {
    const apiRequest = vi.fn()
    installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "先体验再注册，3 分钟看懂怎么用" })

    // 步骤 1：提交报备单
    await user.click(screen.getByRole("button", { name: "提交报备单（仿真演示）" }))
    const accepted = await screen.findByText(/报备单已受理/)
    expect(accepted).toBeVisible()
    expect(screen.getByText(/【示例演示】报备单 FDE-DEMO-0001/)).toBeVisible()
    expect(screen.getByText(/自保护期设定起算/)).toBeVisible()

    // 步骤 2 → 3
    await user.click(screen.getByRole("button", { name: "继续：看确权流转" }))
    await user.click(screen.getByRole("button", { name: /确认「企业确认」/ }))
    await user.click(screen.getByRole("button", { name: /确认「平台确权」/ }))
    await user.click(screen.getByRole("button", { name: /确认「保护期生效」/ }))

    // 步骤 4：分账测算（ADR-011 口径：平台 30% / 拉单 21% / 交付 35%）
    expect(await screen.findByRole("heading", { name: "这一单大致怎么分（示例口径）" })).toBeVisible()
    expect(screen.getAllByText(/示例口径/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/平台 30%/).length).toBeGreaterThan(0)
    expect(screen.getByText(/拉单方（你）21%/)).toBeVisible()
    expect(screen.getByText(/交付方 35%/)).toBeVisible()
    expect(screen.getByText(/不构成收益承诺/)).toBeVisible()

    // 步骤 5：注册转化
    await user.click(screen.getByRole("button", { name: "继续：去注册锁定这个商机" }))
    expect(await screen.findByRole("heading", { name: "注册后，这个商机就是你的" })).toBeVisible()
    const registerLink = screen.getByRole("link", { name: "带草稿去注册（去注册）" })
    expect(registerLink).toHaveAttribute("href", "#register?entry=founder")

    // 点击终点 → 草稿写回（键位与注册页一致）
    await user.click(registerLink)
    const raw = window.sessionStorage.getItem("fde_try_draft_v1")
    expect(raw).toBeTruthy()
    expect(JSON.parse(raw as string)).toMatchObject({ pain: "获客难" })

    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("交付者沙盘可推进仿真任务与门禁，并保留标准单包与不做边界", async () => {
    const apiRequest = vi.fn()
    installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "先体验再注册，3 分钟看懂怎么用" })
    await user.click(screen.getByRole("tab", { name: "我是交付者（接单）" }))

    expect(screen.getAllByText(/¥19,250/).length).toBeGreaterThan(0)
    expect(screen.getByText(/明确不做（防需求蔓延）/)).toBeVisible()
    expect(screen.getByText(/验收过关口径/)).toBeVisible()
    expect(screen.getByText(/六城自动派单撮合引擎默认关闭/)).toBeVisible()

    // G1–G9 门禁进度在场（只列名称，不复述判定逻辑）
    expect(screen.getByText("线索资格门")).toBeVisible()
    expect(screen.getByText("试点毕业门")).toBeVisible()

    // 勾选 G6 相关任务 → 弹出「示例演示」留痕 toast
    await user.click(screen.getByRole("checkbox", { name: /50 条基准题盲测/ }))
    expect(await screen.findByText(/验收留痕已登记（示例）/)).toBeVisible()

    // 门禁状态推进
    expect(screen.getAllByText("已推进").length).toBeGreaterThan(0)

    // 注册入口 href 正确（不点击，避免 hash 导航离开沙盘页）
    expect(screen.getByRole("link", { name: "注册并申请入池接单（去注册）" })).toHaveAttribute(
      "href",
      "#register?entry=deliverer",
    )
    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("企业主沙盘按行业生成体检示例，带角标且不含分数评级", async () => {
    const apiRequest = vi.fn()
    installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "先体验再注册，3 分钟看懂怎么用" })
    await user.click(screen.getByRole("tab", { name: "我是企业主（找服务商）" }))

    expect(screen.getByText(/示例内容 · 非实时诊断结果/)).toBeVisible()
    await user.click(screen.getByRole("button", { name: "生成体检报告（示例演示）" }))

    expect(await screen.findByRole("heading", { name: /外贸 \/ 出口型工厂 · AI 落地体检/ })).toBeVisible()
    expect(screen.getByText(/示例案例 · 据公开案例整理/)).toBeVisible()
    // 无分数、无评级百分比、无补贴金额
    expect(screen.queryByText(/评分[:：]/)).not.toBeInTheDocument()
    expect(screen.queryByText(/命中率\s*\d+%/)).not.toBeInTheDocument()

    const registerLink = screen.getByRole("link", { name: "注册企业账号，开始第一步（去注册）" })
    expect(registerLink).toHaveAttribute("href", "#register?entry=enterprise")
    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("区域合作商 Tab 保留既有说明并跳转合作申请入口", async () => {
    const apiRequest = vi.fn()
    installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "先体验再注册，3 分钟看懂怎么用" })
    await user.click(screen.getByRole("tab", { name: "我是区域合作商（市代/省代）" }))

    expect(screen.getByText(/每行政区一位独家/)).toBeVisible()
    expect(screen.getByRole("link", { name: "提交区域合作申请（去注册）" })).toHaveAttribute(
      "href",
      "#register?entry=partner",
    )
    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("三个沙盘源码零网络请求（静态断言）", async () => {
    const fs = await import("node:fs")
    const path = await import("node:path")
    const base = path.resolve(process.cwd(), "src/renderer/src/commercial")
    for (const file of ["TryFounderWizard.tsx", "TryDelivererConsole.tsx", "TryEnterpriseDiag.tsx"]) {
      const raw = fs.readFileSync(path.join(base, file), "utf8")
      // 去掉块注释与行注释后再断言（注释里提到 fetch 属守则说明，非真实调用）
      const source = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "")
      expect(source, `${file} 不得出现网络请求`).not.toMatch(/fetch\s*\(|XMLHttpRequest|EventSource|WebSocket/)
      expect(source, `${file} 不得引用 /api/ 路径`).not.toMatch(/["'`]\/api\//)
    }
  })
})
