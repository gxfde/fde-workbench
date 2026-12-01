// @vitest-environment jsdom

import "@testing-library/jest-dom/vitest"

import React from "react"
import { cleanup, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { App } from "../../src/renderer/src/App"
import { bridge, installBridge, ok } from "./test-utils"

const VERIFY_URL = "/api/v1/registrations/verify"
const DEMO_TOKEN = "tok_demo_123-abc"

/**
 * 邮箱验证结果页（公开面）：令牌由后端一次性消费，前端只读结果；
 * token 卫生＝不打印日志、不写持久化存储、回跳链接不带令牌。
 */

function mockBridge(apiRequest: ReturnType<typeof vi.fn>) {
  installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
}

beforeEach(() => {
  location.hash = `#/verify-email/${DEMO_TOKEN}`
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  location.hash = ""
})

describe("邮箱验证结果页（公开面）", () => {
  it("hash 路由直达：消费走免鉴权直连（accessToken 空串、URL/载荷正确）", async () => {
    const apiRequest = vi.fn().mockResolvedValue(
      ok({ status: 200, data: { user_id: "u-1", username: "ent.a", registration_state: "active" }, error: null }),
    )
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)

    expect(await screen.findByRole("heading", { name: "邮箱验证" })).toBeInTheDocument()
    expect(await screen.findByRole("status")).toHaveTextContent("邮箱验证成功")
    expect(apiRequest).toHaveBeenCalledTimes(1)
    const [path, options] = apiRequest.mock.calls[0]
    expect(path).toBe(VERIFY_URL)
    expect(options.method).toBe("POST")
    expect(options.accessToken).toBe("")
    expect(options.body).toEqual({ token: DEMO_TOKEN })
  })

  it("active 态：成功提示 + 「前往登录」回跳链接不带令牌", async () => {
    const apiRequest = vi.fn().mockResolvedValue(
      ok({ status: 200, data: { user_id: "u-1", username: "ent.a", registration_state: "active" }, error: null }),
    )
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    await screen.findByRole("heading", { name: "邮箱验证" })

    expect(await screen.findByRole("status")).toHaveTextContent("账号已激活")
    const link = await screen.findByRole("link", { name: "前往登录" })
    expect(link).toHaveAttribute("href", "#login")
    expect(link.getAttribute("href")).not.toContain(DEMO_TOKEN)
  })

  it("pending_review 态：提示等待平台管理员审核", async () => {
    const apiRequest = vi.fn().mockResolvedValue(
      ok({ status: 200, data: { user_id: "u-2", username: "ent.b", registration_state: "pending_review" }, error: null }),
    )
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    await screen.findByRole("heading", { name: "邮箱验证" })

    expect(await screen.findByRole("status")).toHaveTextContent("审核")
    expect(screen.getByRole("status")).toHaveTextContent("待平台管理员审核")
  })

  it("后端拒绝（令牌过期/已用）如实呈现，不伪造成功", async () => {
    const apiRequest = vi.fn().mockResolvedValue(
      ok({ status: 410, data: null, error: { code: "verification_token_expired", message: "验证链接已过期，请重新获取。" } }),
    )
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)

    expect(await screen.findByRole("alert")).toHaveTextContent("验证链接已过期")
    expect(screen.queryByRole("status")).not.toBeInTheDocument()
  })

  it("token 卫生：不写日志、不写持久化存储（消费动作只发生一次）", async () => {
    const logSpy = vi.spyOn(console, "log")
    const infoSpy = vi.spyOn(console, "info")
    const setItemSpy = vi.spyOn(Storage.prototype, "setItem")
    const apiRequest = vi.fn().mockResolvedValue(
      ok({ status: 200, data: { user_id: "u-3", username: "ent.c", registration_state: "active" }, error: null }),
    )
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    await screen.findByRole("heading", { name: "邮箱验证" })

    expect(await screen.findByRole("status")).toHaveTextContent("邮箱验证成功")
    for (const spy of [logSpy, infoSpy]) {
      for (const call of spy.mock.calls) {
        expect(JSON.stringify(call)).not.toContain(DEMO_TOKEN)
      }
    }
    expect(setItemSpy).not.toHaveBeenCalled()
    expect(apiRequest).toHaveBeenCalledTimes(1)
  })

  it("路径→hash 桥接：命中 /verify-email 改写 hash 并清除地址栏 query", async () => {
    const { bridgeVerifyEmailPath } = await import(
      "../../src/renderer/src/auth/VerifyEmailPage"
    )
    const replaceSpy = vi.spyOn(window.history, "replaceState").mockImplementation(() => {})

    const hit = bridgeVerifyEmailPath("/verify-email", `?token=${encodeURIComponent(DEMO_TOKEN)}`)
    expect(hit).toBe(true)
    expect(replaceSpy).toHaveBeenCalledWith(null, "", "/verify-email")
    expect(window.location.hash).toBe(`#/verify-email/${DEMO_TOKEN}`)

    // 非 verify-email 路径不命中（桌面 file:// 形态不触发）
    const miss = bridgeVerifyEmailPath("/index.html", "")
    expect(miss).toBe(false)
  })
})
