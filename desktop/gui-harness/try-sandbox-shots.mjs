// 免注册体验中心 · 仿真沙盘视觉走查（goal-trydemo）
//
// 用法：node desktop/gui-harness/try-sandbox-shots.mjs <tag> [baseUrl]
// 产出：desktop/gui-harness/shots/<tag>/ 下四张截图
//   01-try-founder.png   创业者沙盘第 1 步（报备商机 + 破冰工具箱）
//   02-try-founder-step4.png  创业者沙盘第 4 步（分账测算）
//   03-try-deliverer.png 交付者沙盘（接单池 + 仿真项目面板）
//   04-try-enterprise.png 企业主沙盘（体检报告）
//
// 关键校验：**零网络请求**（除页面自身资源外不得有 XHR/fetch）＋ 控制台零错误。
import { chromium } from "playwright-core"
import { mkdirSync } from "node:fs"
import { dirname, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const here = dirname(fileURLToPath(import.meta.url))
const tag = process.argv[2] ?? "try-sandbox"
const shotDir = resolve(here, "shots", tag)
mkdirSync(shotDir, { recursive: true })

const BASE = process.argv[3] ?? process.env.FDE_HARNESS_URL ?? "http://127.0.0.1:7788"

const errors = []
const requests = []

async function main() {
  const browser = await chromium.launch()
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const page = await ctx.newPage()

  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes("frame-ancestors")) errors.push(m.text())
  })
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`))
  // 记录所有请求——沙盘页不得有任何 XHR/fetch（页面自身静态资源除外）
  page.on("request", (r) => {
    const url = r.url()
    const isAsset = /\.(js|css|png|jpg|svg|woff2?|ico)(\?|$)/.test(url)
    if (!isAsset && !url.startsWith("data:")) requests.push(`${r.method()} ${url}`)
  })

  // ① 创业者沙盘第 1 步
  await page.goto(`${BASE}/#try/enterprise`, { waitUntil: "domcontentloaded" })
  await page.waitForTimeout(1500)

  await page.goto(`${BASE}/#try/founder`, { waitUntil: "domcontentloaded" })
  await page.waitForTimeout(1500)
  await page.screenshot({ path: resolve(shotDir, "01-try-founder.png"), fullPage: true })
  console.log("[shot] 01-try-founder")

  // ② 走完向导到第 4 步（分账测算）
  await page.getByRole("button", { name: "提交报备单（仿真演示）" }).click()
  await page.waitForTimeout(400)
  await page.getByRole("button", { name: "继续：看确权流转" }).click()
  await page.waitForTimeout(300)
  await page.getByRole("button", { name: /确认「企业确认」/ }).click()
  await page.waitForTimeout(200)
  await page.getByRole("button", { name: /确认「平台确权」/ }).click()
  await page.waitForTimeout(200)
  await page.getByRole("button", { name: /确认「保护期生效」/ }).click()
  await page.waitForTimeout(500)
  await page.screenshot({ path: resolve(shotDir, "02-try-founder-step4.png"), fullPage: true })
  console.log("[shot] 02-try-founder-step4")

  // ③ 交付者沙盘
  await page.goto(`${BASE}/#try/deliverer`, { waitUntil: "domcontentloaded" })
  await page.waitForTimeout(1500)
  await page.getByRole("checkbox").first().click()
  await page.waitForTimeout(500)
  await page.screenshot({ path: resolve(shotDir, "03-try-deliverer.png"), fullPage: true })
  console.log("[shot] 03-try-deliverer")

  // ④ 企业主沙盘
  await page.goto(`${BASE}/#try/enterprise`, { waitUntil: "domcontentloaded" })
  await page.waitForTimeout(1500)
  await page.getByRole("button", { name: "生成体检报告（示例演示）" }).click()
  await page.waitForTimeout(500)
  await page.screenshot({ path: resolve(shotDir, "04-try-enterprise.png"), fullPage: true })
  console.log("[shot] 04-try-enterprise")

  console.log(`\n[out-of-band requests] ${requests.length}`)
  if (requests.length) console.log(requests.slice(0, 10).join("\n"))
  console.log(errors.length ? `\n[console errors] ${errors.length}\n` + errors.slice(0, 10).join("\n") : "\n[no console errors]")

  await browser.close()
}

main().catch((e) => { console.error(e); process.exit(1) })
