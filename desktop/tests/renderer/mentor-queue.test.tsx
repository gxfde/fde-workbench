// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest"

import React from "react"
import { cleanup, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  user: { id: "actor-1", role: "fde_engineer" },
}))
vi.mock("../../src/renderer/src/auth/AuthProvider", () => ({ useAuth: () => mocks }))

import { ApiClientError } from "../../src/renderer/src/api/client"
import { MentorQueuePage } from "../../src/renderer/src/commercial/MentorQueuePage"

const QUEUE_PATH = "/api/v1/commercial/mentor/queue"

function traineeRow(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: "tr-1",
    user_id: "user-founder-1",
    trainee_display_name: "学员甲",
    purchased_at: "2026-11-20T08:00:00+00:00",
    valid_from: "2026-11-20T08:00:00+00:00",
    valid_until: null,
    expired: false,
    note: null,
    ...overrides,
  }
}

function teachingCaseRow(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: "pkg-1",
    package_code: "PKG-TEACH-01",
    scope_summary: "教学案例·交付物 A",
    client_code: "codename-a",
    client_city: "苏州",
    onsite_required: true,
    deadline: "2026-12-31",
    dispatch_status: "published",
    ...overrides,
  }
}

beforeEach(() => {
  mocks.apiRequest.mockReset()
  mocks.user = { id: "actor-1", role: "fde_engineer" }
})

afterEach(() => {
  cleanup()
})

it("导师队列：身份卡＋学员段＋教学案例段渲染（单端点一次调用）", async () => {
  mocks.apiRequest.mockImplementation(async (path: string) => {
    if (String(path) === QUEUE_PATH) {
      return {
        data: {
          identity: {
            via: "main_role",
            certified: true,
            assignment: null,
          },
          trainees: [traineeRow()],
          teaching_cases: [teachingCaseRow()],
        },
        error: null,
      }
    }
    throw new Error("unexpected path " + String(path))
  })

  render(<MentorQueuePage />)
  await waitFor(() => {
    expect(screen.getByText("学员甲")).toBeInTheDocument()
  })
  expect(screen.getByText(/主分层（交付者）/)).toBeInTheDocument()
  expect(screen.getByText("PKG-TEACH-01")).toBeInTheDocument()
  expect(screen.getByText(/教学案例·交付物 A/)).toBeInTheDocument()
  expect(screen.getByText(/需到场/)).toBeInTheDocument()
  const calls = mocks.apiRequest.mock.calls.map((c) => String(c[0]))
  expect(calls).toEqual([QUEUE_PATH])
})

it("非导师 403：呈现空态指引，不显示错误告警", async () => {
  mocks.apiRequest.mockImplementation(async () => {
    throw new ApiClientError(
      { code: "mentor_required", message: "导师队列仅对导师身份开放。" },
      403
    )
  })

  render(<MentorQueuePage />)
  await waitFor(() => {
    expect(screen.getByText(/当前账号不是导师/)).toBeInTheDocument()
  })
  expect(screen.queryByRole("alert")).not.toBeInTheDocument()
  expect(screen.queryByText("陪跑学员")).not.toBeInTheDocument()
})

it("白名单纪律：响应中的脏行（缺类型字段）被滤除不渲染", async () => {
  mocks.apiRequest.mockImplementation(async (path: string) => {
    if (String(path) === QUEUE_PATH) {
      return {
        data: {
          identity: { via: "assignment", certified: true, assignment: { id: "a-1", source_uri: "fdeops://x.md" } },
          trainees: [traineeRow(), { id: "tr-dirty" }],
          teaching_cases: [teachingCaseRow(), { id: "pkg-dirty" }],
        },
        error: null,
      }
    }
    throw new Error("unexpected path " + String(path))
  })

  render(<MentorQueuePage />)
  await waitFor(() => {
    expect(screen.getByText("学员甲")).toBeInTheDocument()
  })
  expect(screen.queryByText("tr-dirty")).not.toBeInTheDocument()
  expect(screen.queryByText("pkg-dirty")).not.toBeInTheDocument()
  expect(screen.getByText("PKG-TEACH-01")).toBeInTheDocument()
  // 兼任承载身份卡：显示书面依据指针
  expect(screen.getByText(/兼任聘任/)).toBeInTheDocument()
})
