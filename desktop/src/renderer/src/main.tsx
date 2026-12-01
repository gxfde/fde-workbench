import { StrictMode } from "react"
import { createRoot } from "react-dom/client"

import { App } from "./App"
import { PRODUCT_NAME } from "../../shared/brand"
import "./styles.css"
import "./pages/pages.css"

// 红线①：index.html 的 <title> 是静态初值，渲染入口用它运行时覆盖——
// 改名只改 shared/brand.ts，不再同步 HTML（HTML 初值仅是首帧占位）。
document.title = PRODUCT_NAME

// 邮箱验证链接是后端构造的路径形式 `/verify-email?token=…`（registration/service.py
// 单一契约，不可改）；web 端静态部署落到 SPA 后桥接成 hash 路由（桌面 file:// 不命中）。
import { bridgeVerifyEmailPath } from "./auth/VerifyEmailPage"

bridgeVerifyEmailPath(window.location.pathname, window.location.search)

const root = document.getElementById("root")
if (!root) throw new Error("Renderer root is missing.")

createRoot(root).render(<StrictMode><App /></StrictMode>)
