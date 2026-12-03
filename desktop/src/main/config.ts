import { isAbsolute, relative } from "node:path"
import { fileURLToPath } from "node:url"

export const DEVELOPMENT_API_URL = "http://127.0.0.1:8010"
// H-04（三仓审计 R1）：正式打包态默认直连官方域；白名单收敛可信任 https 主机，
// 防止陌生 https 域名接收口令与 Bearer 凭据。
export const DEFAULT_PRODUCTION_API_URL = "https://app.fde18.com"
export const ALLOWED_PRODUCTION_API_HOSTS: readonly string[] = [
  "app.fde18.com",
]

export interface ApiUrlEnvironment {
  isPackaged: boolean
  allowPackagedLocalApi?: boolean
  allowedHosts?: readonly string[]
}

export interface RendererUrlEnvironment {
  isPackaged: boolean
  rendererRoot: string
  developmentUrl?: string
}

export function resolveApiBaseUrl(
  configuredUrl: string | undefined,
  environment: ApiUrlEnvironment,
): string {
  const candidate = configuredUrl ?? (environment.isPackaged ? undefined : DEVELOPMENT_API_URL)
  if (!candidate) {
    throw new Error("FDE_DESKTOP_API_URL is required in production.")
  }

  let url: URL
  try {
    url = new URL(candidate)
  } catch {
    throw new Error("FDE_DESKTOP_API_URL must be a valid absolute URL.")
  }

  if (
    url.username ||
    url.password ||
    url.pathname !== "/" ||
    url.search ||
    url.hash
  ) {
    throw new Error("FDE_DESKTOP_API_URL must contain only an origin.")
  }

  const normalized = url.origin
  if (url.protocol === "https:") {
    if (environment.isPackaged) {
      const allowedHosts = (environment.allowedHosts ?? ALLOWED_PRODUCTION_API_HOSTS).map(
        (host) => host.toLowerCase(),
      )
      if (!allowedHosts.includes(url.hostname.toLowerCase())) {
        throw new Error(
          `FDE_DESKTOP_API_URL host "${url.hostname}" is not in the allowed production API host allowlist.`,
        )
      }
    }
    return normalized
  }

  if (
    (!environment.isPackaged
      && url.protocol === "http:"
      && url.hostname === "127.0.0.1"
      && url.port !== "")
    || (
      normalized === DEVELOPMENT_API_URL
      && environment.allowPackagedLocalApi === true
    )
  ) {
    return normalized
  }

  throw new Error(
    "FDE_DESKTOP_API_URL must use HTTPS (except an explicitly enabled exact local API URL).",
  )
}

export interface PackagedApiResolutionInput {
  isPackaged: boolean
  runtimeApiUrl: string | undefined
  packagedApiUrl: string | undefined
  allowPackagedLocalApi?: boolean
  allowedHosts?: readonly string[]
}

export function resolveEffectiveApiBaseUrl(input: PackagedApiResolutionInput): string {
  // H-04（三仓审计 R1）：打包态忽略外部注入的 FDE_DESKTOP_API_URL，防止运行时劫持；
  // 仅非打包开发态允许使用 runtimeApiUrl 覆盖。
  const configuredUrl = input.isPackaged
    ? input.packagedApiUrl
    : (input.runtimeApiUrl ?? input.packagedApiUrl)
  return resolveApiBaseUrl(configuredUrl, {
    isPackaged: input.isPackaged,
    allowPackagedLocalApi: input.isPackaged && input.allowPackagedLocalApi === true,
    allowedHosts: input.allowedHosts,
  })
}

export function isAllowedRendererUrl(
  candidate: string,
  environment: RendererUrlEnvironment,
): boolean {
  if (!environment.isPackaged && environment.developmentUrl) {
    try {
      const target = new URL(candidate)
      const development = new URL(environment.developmentUrl)
      return (
        (development.protocol === "http:" || development.protocol === "https:") &&
        target.origin === development.origin
      )
    } catch {
      return false
    }
  }

  try {
    const url = new URL(candidate)
    if (url.protocol !== "file:" || url.search) {
      return false
    }
    let child: string
    try {
      // 分隔符归一：win32 relative() 产反斜杠，统一成 / 再判前缀逃逸。
      child = relative(environment.rendererRoot, fileURLToPath(url)).replaceAll(
        "\\",
        "/",
      )
    } catch {
      // posix 风格 file URL（无盘符）在 win32 上 fileURLToPath 会抛
      // ERR_INVALID_FILE_URL_PATH——回退为 URL pathname 与归一化 rendererRoot
      // 的纯 posix 相对比较，包含性判定不放宽。
      const root = environment.rendererRoot.replaceAll("\\", "/")
      const target = decodeURIComponent(url.pathname).replaceAll("\\", "/")
      child = posixRelative(root, target)
    }
    return (
      child === "" || (child !== ".." && !child.startsWith("../") && !isAbsolute(child))
    )
  } catch {
    return false
  }
}

function posixRelative(from: string, to: string): string {
  const base = from.split("/").filter(Boolean)
  const target = to.split("/").filter(Boolean)
  let shared = 0
  while (shared < base.length && shared < target.length && base[shared] === target[shared]) {
    shared += 1
  }
  const ups = base.length - shared
  if (ups > 0) {
    return "../".repeat(ups) + target.slice(shared).join("/")
  }
  return target.slice(shared).join("/")
}
