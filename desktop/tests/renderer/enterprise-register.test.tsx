// @vitest-environment jsdom

import "@testing-library/jest-dom/vitest"

import React from "react"
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { App } from "../../src/renderer/src/App"
import { bridge, installBridge, ok } from "./test-utils"

const ENTERPRISE_REGISTER_URL = "/api/v1/auth/register/enterprise"
const PARTNER_REGISTER_URL = "/api/v1/auth/register/partner"
const RESEND_URL = "/api/v1/auth/registrations/resend"

/**
 * 四入口统一注册页（**公开面**；兼容 `#enterprise-register`）：
 * 未登录可达、挂载期零探测、免鉴权直连（`accessToken: ""`）、适配 201、
 * `verification_email: "failed"` 显式兜底、`resend` 202 + 60s 冷却、
 * `partner` 严格闭集 `{ org_name, region_name }`。
 */

function mockBridge(apiRequest: ReturnType<typeof vi.fn>) {
  installBridge(bridge({ refresh: vi.fn().mockResolvedValue(ok(null)), apiRequest }))
}

async function fillAndSubmitEnterprise(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.type(screen.getByLabelText("企业名称（代号）"), "示例企业甲")
  await user.type(screen.getByLabelText("统一社会信用代码"), "91110000ABCD0000XY")
  await user.type(screen.getByLabelText("账号"), "ent.a")
  await user.type(screen.getByLabelText("邮箱"), "ent.a@example.com")
  await user.type(screen.getByLabelText("密码"), "entropy-1")
  await user.type(screen.getByLabelText("要解决的业务问题"), "固件交付周期长，需要自动化流水线。")
  await user.click(screen.getByRole("checkbox"))
  await user.click(screen.getByRole("button", { name: "提交注册" }))
}

beforeEach(() => {
  location.hash = "#enterprise-register"
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  location.hash = ""
})

describe("四入口统一注册页（公开面，兼容 #enterprise-register）", () => {
  it("未登录时可达且顶替登录页，挂载期零探测请求", async () => {
    const apiRequest = vi.fn().mockResolvedValue(ok({ status: 201, data: null, error: null }))
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)

    expect(await screen.findByRole("heading", { name: "企业注册" })).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "登录" })).not.toBeInTheDocument()
    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("企业入口提交走免鉴权统一接口（201）且载荷逐键正确", async () => {
    const apiRequest = vi.fn().mockResolvedValue(
      ok({
        status: 201,
        data: {
          user_id: "u-1",
          username: "ent.a",
          subject_key: "91110000ABCD0000XY",
          registration_state: "pending_email",
          verification_email: "sent",
        },
        error: null,
      }),
    )
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "企业注册" })
    await fillAndSubmitEnterprise(user)

    const status = await screen.findByRole("status")
    expect(status).toHaveTextContent("注册成功")
    expect(status).toHaveTextContent("ent.a")
    expect(status).toHaveTextContent("91110000ABCD0000XY")
    expect(status).toHaveTextContent("验证邮件")
    expect(status).toHaveTextContent("不可登录")
    expect(apiRequest).toHaveBeenCalledTimes(1)
    const [path, options] = apiRequest.mock.calls[0]
    expect(path).toBe(ENTERPRISE_REGISTER_URL)
    expect(options.method).toBe("POST")
    expect(options.accessToken).toBe("")
    expect(options.body).toEqual({
      username: "ent.a",
      display_name: "示例企业甲",
      password: "entropy-1",
      email: "ent.a@example.com",
      subject_key: "91110000ABCD0000XY",
      problem_description: "固件交付周期长，需要自动化流水线。",
    })
  })

  it("verification_email=failed 时显式提示并支持重发验证邮件（202 + 60s 冷却）", async () => {
    const apiRequest = vi
      .fn()
      .mockResolvedValueOnce(
        ok({
          status: 201,
          data: {
            user_id: "u-2",
            username: "founder.a",
            registration_state: "pending_email",
            verification_email: "failed",
          },
          error: null,
        }),
      )
      .mockResolvedValueOnce(
        ok({
          status: 202,
          data: { status: "accepted" },
          error: null,
        }),
      )
    location.hash = "#register?entry=founder"
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "创业者注册" })
    await user.type(screen.getByLabelText("姓名或称呼"), "张老板")
    await user.type(screen.getByLabelText("账号"), "founder.a")
    await user.type(screen.getByLabelText("邮箱"), "founder.a@example.com")
    await user.type(screen.getByLabelText("密码"), "entropy-1")
    await user.click(screen.getByRole("checkbox"))
    await user.click(screen.getByRole("button", { name: "提交注册" }))

    const status = await screen.findByRole("status")
    expect(status).toHaveTextContent("暂时发送失败")

    const resendBtn = screen.getByRole("button", { name: "重发验证邮件" })
    await user.click(resendBtn)

    expect(apiRequest).toHaveBeenCalledTimes(2)
    expect(apiRequest.mock.calls[1][0]).toBe(RESEND_URL)
    expect(apiRequest.mock.calls[1][1].body).toEqual({ username: "founder.a" })
    expect(await screen.findByRole("button", { name: /重发验证邮件（60s）/ })).toBeDisabled()
  })

  it("区域合作商（partner）入口严守 intake 闭集 { org_name, region_name }", async () => {
    const apiRequest = vi.fn().mockResolvedValue(
      ok({
        status: 201,
        data: {
          user_id: "u-3",
          username: "partner.gz",
          registration_state: "pending_email",
          verification_email: "sent",
        },
        error: null,
      }),
    )
    location.hash = "#register?entry=partner"
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "区域合作商注册" })
    await user.type(screen.getByLabelText("姓名或称呼"), "李总")
    await user.selectOptions(screen.getByLabelText("意向合作级别"), "省代")
    await user.type(screen.getByLabelText("意向区域"), "广东省")
    await user.type(screen.getByLabelText("机构名称（可选）"), "华南数字化服务")
    await user.type(screen.getByLabelText("账号"), "partner.gz")
    await user.type(screen.getByLabelText("邮箱"), "partner.gz@example.com")
    await user.type(screen.getByLabelText("密码"), "entropy-1")
    await user.click(screen.getByRole("checkbox"))
    await user.click(screen.getByRole("button", { name: "提交注册" }))

    expect(await screen.findByRole("status")).toHaveTextContent("注册成功")
    const [path, options] = apiRequest.mock.calls[0]
    expect(path).toBe(PARTNER_REGISTER_URL)
    expect(options.body.intake).toEqual({
      region_name: "省代 · 广东省",
      org_name: "华南数字化服务",
    })
    expect(Object.keys(options.body.intake).sort()).toEqual(["org_name", "region_name"])
  })

  it("服务端拒绝（限流 429）如实呈现，不伪造成功", async () => {
    const apiRequest = vi.fn().mockResolvedValue(
      ok({
        status: 429,
        data: null,
        error: {
          code: "registration_rate_limited",
          message: "注册尝试过于频繁，请明日再试。",
        },
      }),
    )
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "企业注册" })
    await fillAndSubmitEnterprise(user)

    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("手机热点")
    expect(alert).toHaveTextContent("https://fde18.com/contact/")
    expect(screen.queryByRole("status")).not.toBeInTheDocument()
  })

  it("未勾选隐私说明时拦截提交（后端零调用）", async () => {
    const apiRequest = vi.fn().mockResolvedValue(ok({ status: 201, data: null, error: null }))
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "企业注册" })
    await user.type(screen.getByLabelText("企业名称（代号）"), "示例企业甲")
    await user.type(screen.getByLabelText("统一社会信用代码"), "91110000ABCD0000XY")
    await user.type(screen.getByLabelText("账号"), "ent.p")
    await user.type(screen.getByLabelText("邮箱"), "ent.p@example.com")
    await user.type(screen.getByLabelText("密码"), "entropy-1")
    await user.type(screen.getByLabelText("要解决的业务问题"), "未勾隐私负例。")
    await user.click(screen.getByRole("button", { name: "提交注册" }))

    expect(await screen.findByRole("alert")).toHaveTextContent("隐私说明")
    expect(apiRequest).not.toHaveBeenCalled()
  })

  it("USCC 预检：长度不足或含非法字符即拦（后端零调用）", async () => {
    const apiRequest = vi.fn().mockResolvedValue(ok({ status: 201, data: null, error: null }))
    mockBridge(apiRequest)
    const { renderApp } = await import("./test-utils")
    renderApp(<App />)
    const user = userEvent.setup()

    await screen.findByRole("heading", { name: "企业注册" })
    await user.type(screen.getByLabelText("企业名称（代号）"), "示例企业甲")
    await user.type(screen.getByLabelText("统一社会信用代码"), "91110000ABSD0000XY")
    await user.type(screen.getByLabelText("账号"), "ent.d")
    await user.type(screen.getByLabelText("邮箱"), "ent.d@example.com")
    await user.type(screen.getByLabelText("密码"), "entropy-1")
    await user.type(screen.getByLabelText("要解决的业务问题"), "预检负例。")
    await user.click(screen.getByRole("checkbox"))
    await user.click(screen.getByRole("button", { name: "提交注册" }))

    expect(await screen.findByRole("alert")).toHaveTextContent("非法字符")
    expect(apiRequest).not.toHaveBeenCalled()
  })
})
