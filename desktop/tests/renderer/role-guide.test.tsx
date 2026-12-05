// @vitest-environment jsdom

import "@testing-library/jest-dom/vitest"

import React from "react"
import { cleanup, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { App } from "../../src/renderer/src/App"
import type { UserDto } from "../../src/shared/contracts"
import { shouldAutoGuide } from "../../src/renderer/src/auth/RoleGuidePage"
import { adminUser, authResult, bridge, installBridge, ok } from "./test-utils"

function viewerWithEntry(entry: string, id = "viewer-guide-1"): UserDto {
  return {
    ...adminUser,
    id,
    username: `viewer.${entry}`,
    displayName: "注册账号",
    role: "viewer",
    registrationEntry: entry,
  }
}

beforeEach(() => {
  location.hash = ""
  sessionStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  location.hash = ""
  sessionStorage.clear()
})

describe("R3·B-5：注册后按角色首屏引导（#guide）", () => {
  it("viewer+founder 登录落地空 hash ⇒ 自动导入 #guide，展示诚实 CTA（外链诊断＋沙盘＋人工报备）且零 API 调用", async () => {
    const user = viewerWithEntry("founder")
    const apiRequest = vi.fn()
    installBridge(
      bridge({
        refresh: vi.fn().mockResolvedValue(ok(authResult(user))),
        apiRequest,
      }),
    )
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)

    expect(await screen.findByRole("heading", { name: /创业者（拉单）——第一件可做的事/ })).toBeVisible()
    expect(screen.getByText("先跑一次免费诊断")).toBeVisible()
    expect(screen.getByText("沙盘演练：报备 → 确权 → 分账")).toBeVisible()
    expect(screen.getByText("正式报备商机")).toBeVisible()
    // 诚实性：报备/诊断是外链人工通道，不伪造自助入口
    expect(screen.getAllByRole("link", { name: "前往（新窗口）" }).length).toBeGreaterThanOrEqual(2)
    // 引导页自身零业务 API 调用（重定向前首帧 ProjectsPage 的列表拉取除外）
    const fetchedPaths = apiRequest.mock.calls.map((call) => String(call[0]))
    expect(fetchedPaths.every((path) => path.startsWith("/api/v1/projects"))).toBe(true)
    // 首屏导入已落地
    expect(location.hash).toBe("#guide")
    expect(sessionStorage.getItem("fde_guide_seen_v1")).toBe("1")
  })

  it("viewer+deliverer 引导如实声明能力自证走人工通道（不承诺自助入口）", async () => {
    const user = viewerWithEntry("deliverer", "viewer-guide-2")
    installBridge(
      bridge({
        refresh: vi.fn().mockResolvedValue(ok(authResult(user))),
        apiRequest: vi.fn(),
      }),
    )
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)

    expect(await screen.findByRole("heading", { name: /交付工程师（接单）——第一件可做的事/ })).toBeVisible()
    expect(screen.getByText(/能力档案自助入口本期未开放/)).toBeVisible()
  })

  it("viewer+partner 引导指向伙伴运营台（真实自助）", async () => {
    const user = viewerWithEntry("partner", "viewer-guide-3")
    installBridge(
      bridge({
        refresh: vi.fn().mockResolvedValue(ok(authResult(user))),
        apiRequest: vi.fn(),
      }),
    )
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)

    expect(await screen.findByRole("heading", { name: /区域合作商（市代 \/ 省代）——第一件可做的事/ })).toBeVisible()
    expect(screen.getByRole("link", { name: "前往" })).toHaveAttribute("href", "#partner/operations")
  })

  it("shouldAutoGuide 判定矩阵：非 viewer／无入口／非空 hash／已打点 ⇒ 一律不导入", () => {
    expect(shouldAutoGuide({ ...adminUser, role: "viewer", registrationEntry: "founder" }, "")).toBe(true)
    expect(shouldAutoGuide({ ...adminUser, role: "project_lead", registrationEntry: "enterprise" }, "")).toBe(false)
    expect(shouldAutoGuide({ ...adminUser, role: "viewer", registrationEntry: null }, "")).toBe(false)
    expect(shouldAutoGuide({ ...adminUser, role: "viewer", registrationEntry: "founder" }, "#projects")).toBe(false)
    sessionStorage.setItem("fde_guide_seen_v1", "1")
    expect(shouldAutoGuide({ ...adminUser, role: "viewer", registrationEntry: "founder" }, "")).toBe(false)
  })
})
