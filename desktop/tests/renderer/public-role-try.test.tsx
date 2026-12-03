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

describe("免登录公开面：角色体验中心（路线 B 批次 1）", () => {
  it("未登录可达、零网络请求，且展示创业者 4 卡与 ADR-011 标准单金额", async () => {
    const apiRequest = vi.fn()
    installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    expect(await screen.findByRole("heading", { name: "先体验再注册，3 分钟看懂怎么用" })).toBeVisible()
    expect(screen.getByText(/¥11,550/)).toBeVisible()
    expect(screen.getByText(/30 天归属保护期/)).toBeVisible()
    expect(screen.getByRole("link", { name: "返回官网" })).toHaveAttribute("href", "https://fde18.com/")
    expect(screen.getByRole("link", { name: "查看示范体检报告" })).toHaveAttribute("href", "#diagnostics/sample")
    expect(screen.getByRole("link", { name: "打开傻瓜式痛点问卷" })).toHaveAttribute(
      "href",
      "https://diag.fde18.com/#diagnostics",
    )

    // 卡片 4：本地确定性自填演练，零请求并引导跳创业者注册 Tab
    await user.click(screen.getByRole("button", { name: "生成需求摘要与切入建议" }))
    const status = await screen.findByRole("status")
    expect(status).toHaveTextContent("【示例演示】")
    expect(status).toHaveTextContent("进场前必问（防踩坑确认）")
    expect(screen.getByRole("link", { name: "保存并报备锁客（去注册）" })).toHaveAttribute(
      "href",
      "#register?entry=founder",
    )
    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("支持切换交付者与区域合作商体验区，并带入口参数跳转注册页", async () => {
    const apiRequest = vi.fn()
    installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "先体验再注册，3 分钟看懂怎么用" })

    await user.click(screen.getByRole("tab", { name: "我是交付者（接单）" }))
    expect(screen.getByText(/¥19,250/)).toBeVisible()
    expect(screen.getByText(/明确不做（防需求蔓延）/)).toBeVisible()
    expect(screen.getByText(/验收过关口径/)).toBeVisible()
    expect(screen.getByText(/派单撮合引擎当前六城默认关闭/)).toBeVisible()
    await user.click(screen.getByRole("button", { name: "预览 AI 生成方案与验收表样例" }))
    expect(await screen.findByRole("status")).toHaveTextContent("验收核对项 #1（标准问答）")
    expect(screen.getByRole("link", { name: "注册并申请入池接单" })).toHaveAttribute(
      "href",
      "#register?entry=deliverer",
    )

    await user.click(screen.getByRole("tab", { name: "我是区域合作商（市代/省代）" }))
    expect(screen.getByText(/每行政区一位独家/)).toBeVisible()
    expect(screen.getByRole("link", { name: "提交区域合作申请（去注册）" })).toHaveAttribute(
      "href",
      "#register?entry=partner",
    )
    expect(apiRequest).not.toHaveBeenCalled()
  })
})
