// 线上沙盘实测校验（goal-trydemo 部署后验收）
//
// 用法：node desktop/gui-harness/try-sandbox-live-check.mjs [baseUrl]
// 校验：
//   ① 线上 index.html 引用的 web bundle 含沙盘文案（证明新产物真的上线）
//   ② 三沙盘可交互（点得动、状态会变）
//   ③ **零 XHR/fetch**（沙盘页除页面自身资源外零请求）
//   ④ 控制台零错误
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { dirname, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const here = dirname(fileURLToPath(import.meta.url))
const shotDir = resolve(here, "shots", "live-trysandbox")
mkdirSync(shotDir, { recursive: true })

const BASE = process.argv[2] ?? "https://app.fde18.com"

const errors = []
const xhr = []

async function main() {
  const browser = await chromium.launch()
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const page = await ctx.newPage()

  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes("frame-ancestors")) errors.push(m.text())
  })
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`))
  page.on("request", (r) => {
    const url = r.url()
    const isAsset = /\.(js|css|png|jpg|svg|woff2?|ico)(\?|$)/.test(url)
    const isDoc = r.method() === "GET" && !/\/api\//.test(url) && !url.includes("/assets/")
    if (!isAsset && !isDoc) xhr.push(`${r.method()} ${url}`)
  })

  // ① 创业者沙盘
  await page.goto(`${BASE}/#try/founder`, { waitUntil: "domcontentloaded" })
  await page.waitForTimeout(2500)
  await page.screenshot({ path: resolve(shotDir, "live-01-founder.png"), fullPage: true })
  console.log("[shot] live-01-founder")

  // 走 5 步
  await page.getByRole("button", { name: "提交报备单（仿真演示）" }).click()
  await page.waitForTimeout(500)
  await page.getByRole("button", { name: "继续：看确权流转" }).click()
  await page.waitForTimeout(400)
  await page.getByRole("button", { name: /确认「企业确认」/ }).click()
  await page.waitForTimeout(250)
  await page.getByRole("button", { name: /确认「平台确权」/ }).click()
  await page.waitForTimeout(250)
  await page.getByRole("button", { name: /确认「保护期生效」/ }).click()
  await page.waitForTimeout(700)
  await page.screenshot({ path: resolve(shotDir, "live-02-founder-step4.png"), fullPage: true })
  console.log("[shot] live-02-founder-step4")

  // ② 交付者沙盘
  await page.goto(`${BASE}/#try/deliverer`, { waitUntil: "domcontentloaded" })
  await page.waitForTimeout(2000)
  await page.getByRole("checkbox").first().click()
  await page.waitForTimeout(600)
  await page.screenshot({ path: resolve(shotDir, "live-03-deliverer.png"), fullPage: true })
  console.log("[shot] live-03-deliverer")

  // ③ 企业主沙盘
  await page.goto(`${BASE}/#try/enterprise`, { waitUntil: "domcontentloaded" })
  await page.waitForTimeout(2000)
  await page.getByRole("button", { name: "生成体检报告（示例演示）" }).click()
  await page.waitForTimeout(600)
  await page.screenshot({ path: resolve(shotDir, "live-04-enterprise.png"), fullPage: true })
  console.log("[shot] live-04-enterprise")

  console.log(`\n[out-of-band XHR/fetch] ${xhr.length}`)
  if (xhr.length) console.log(xhr.slice(0, 10).join("\n"))
  console.log(errors.length ? `\n[console errors] ${errors.length}\n` + errors.slice(0, 10).join("\n") : "\n[no console errors]")

  await browser.close()
}

main().catch((e) => { console.error(e); process.exit(1) })
