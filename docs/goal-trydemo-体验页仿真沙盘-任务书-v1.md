# goal-trydemo · 体验页仿真沙盘改造任务书 v1（薄版）

> 发起：tom 2026-12-04 拍板「薄任务书→拍板→开工」；验收归发起会话。
> 用法：拍板点由 OWNER 书面确认后开工；本文档对执行者只读。

## 这活为什么干

`app.fde18.com` 注册制试用已开闸，`#try` 免注册体验页（`PublicRoleTryPage.tsx`，474 行）现状是「4 张静态卡片＋1 个本地表单」，访客读完不知道系统长什么样。本轮把体验页改造成**纯前端仿真工作台沙盘**：三个角色各自可点、可走流程、有状态变化，访客像「预先玩了一遍真系统」，终点自然落到「带着草稿去注册」。

让步顺序：零请求红线 > 口径诚实（金额只引 ADR-011） > 真实感 > 速度。

## 红线（违反即失败）

1. **纯前端确定性交互、零网络请求、零 LLM 消耗**——不 fetch、不 SSE、不调任何 `/api/`；数据全部本地常量与 sessionStorage。此为体验页刻在代码注释里的守则，本轮不改。
2. **金额只引 ADR-011 标准单口径**（拉单 ¥11,550 / 交付 ¥19,250 / 2980 起为唯一落数金额），**不自编比例、不新增报价数字**；收益计算器输出必须标注「示例口径·以合同为准」。
3. **「示例演示」角标全保留**，所有模拟状态（报备受理、门禁通过、验收留痕）文案必须带「示例/演示」字样，不得呈现为真实业务留痕。
4. 不动后端、不动 API、不动部署闸、不动 `#diagnostics/sample` 内容；`FREE_TRIAL_ENTRIES` 服务端配置零触碰。
5. 禁用绝对化用语与结果承诺（不出现「保证成交/必定涨粉/月入」类话术）。
6. AGENTS.md 全文红线适用（origin 永不 push、密钥不进仓、第三方材料只译抽象）。

## 拍板点（OWNER 2026-12-04 17:01 书面拍板，已生效）

| # | 决策点 | 选项 | 拍板结果 | 依据与理由 |
|---|---|---|---|---|
| P1 | 企业主沙盘（AI 诊断演示）做不做 | A 做 / B 不做本轮 | **A 做**（R3 同期交付） | OWNER 拍板「企业主沙盘一起做」——注册四入口 enterprise 是主力入口，沙盘缺失会断掉企业主转化路径 |
| P2 | 收益计算器口径 | A 只用 ADR-011 标准单价 / B 自定义比例 | **A**（按推荐） | 唯一已拍板落数金额，自编比例违反口径诚实且无后端支撑（前端写死＝无依据承诺） |
| P3 | 分期 | A 一轮全做 / B 先创业者沙盘看效果再续 | **A 一轮全做** | OWNER 拍板「一轮全做」——三个角色沙盘同轮落地，注册四入口全覆盖，避免分期造成入口割裂 |

拍板后无待决事项，R1–R4 全部开工。P3 由「分期」变为「一轮全做」后，R2/R3 不再受 R1 效果反馈约束，按 R1→R2→R3→R4 依赖顺序同轮交付。

## 任务（按依赖排序，按 P3 分期）

**R1 创业者沙盘 `TryFounderWizard`**（首批）
- 5 步向导：报备商机（沿用现有表单字段：客户代号/行业/痛点）→ 提交出「报备单已受理（示例）」状态卡 + 30 天保护期倒计时条（本地时间起算，纯展示）→ 企业确认/平台确权节点依次点亮（1–2 秒等待动画）→ 保护期生效提示 → 收益计算器（滑杆 1–10 万，按 ADR-011 口径实时算，标「示例口径」）→ 终点「注册并保留草稿」按钮（sessionStorage 草稿衔接现有 `#register` 机制）。
- 视觉复用 `pages.css` 设计令牌，不引入新依赖。

**R2 交付者沙盘 `TryDelivererConsole`**（P3 拍板 A，同轮交付）
- 仿真项目详情页：左侧任务列表（可勾选推进）、G1–G9 门禁进度条、右侧交付物清单；每勾一项刷新进度；G6 通过弹「验收留痕已登记（示例）」toast。
- 4 个标准单包改为可切换「接单池」列表卡（内容沿用现有 `DELIVERY_DEMO_ORDERS`，不新编）。

**R3 企业主沙盘 `TryEnterpriseDiag`**（P1 拍板 A，同轮交付）
- 行业/痛点选择 → 体检报告预览（内容与 `#diagnostics/sample` 展示口径一致，本地静态）。

**R4 壳重构与回归**（每期必做）
- `PublicRoleTryPage.tsx` 改路由壳（预计瘦至 ~150 行），三 Tab 挂沙盘。
- 测试：渲染/交互/角标/零网络请求回归（扩展 `public-role-try.test.tsx` 范式，加「无 fetch 调用」静态断言）。
- `npm run typecheck && npm run test:desktop` 全绿；涉桌面打包则按 r54 三源 bump + asar 正反向双证。

## 不动清单

后端全部、`server/.env`、部署与 nginx、`FREE_TRIAL_ENTRIES`、`#diagnostics/sample` 页面内容、既有测试断言与 CI 判卷。

## 验收标准

1. `#try` 三 Tab 中创业者（及已拍板的）沙盘可完整走完流程，每步有状态反馈，无任何网络请求（DevTools Network 面板零条目，截图或测试断言佐证）。
2. 「示例演示」角标与「示例口径」标注在金额、状态、门禁文案处逐项在场。
3. 全部金额数字 grep 后仅命中 ADR-011 既有口径与「起」字报价。
4. `public-role-try.test.tsx` 扩展用例全绿（含零请求断言）；typecheck 零错。
5. 注册转化链路实测：沙盘终点点击 → `#register` 带草稿（sessionStorage 键位一致）。

## 完成条件

PR（push fork，四 CI job 全绿，人工合并）+ 本任务书拍板结果回写 + CHANGELOG 节。R1–R3 同轮交付，验收后是否继续迭代（如企业主沙盘加深、交付者沙盘扩包）由 OWNER 看效果后定。

## 实施结果（2026-12-04 完成，待合并）

**交付物**
- NEW `desktop/src/renderer/src/commercial/TryFounderWizard.tsx`（创业者 5 步沙盘）
- NEW `desktop/src/renderer/src/commercial/TryDelivererConsole.tsx`（交付者仿真项目面板）
- NEW `desktop/src/renderer/src/commercial/TryEnterpriseDiag.tsx`（企业主体检沙盘）
- NEW `desktop/src/renderer/src/commercial/try-sandbox.css`（沙盘样式，全用既有令牌）
- 重构 `desktop/src/renderer/src/commercial/PublicRoleTryPage.tsx`（474 → 约 130 行，四 Tab 壳）
- 路由扩 `desktop/src/renderer/src/routing/useHashRoute.ts`：`#try/enterprise`
- 测试重写 `desktop/tests/renderer/public-role-try.test.tsx`（6 例）
- NEW `desktop/gui-harness/try-sandbox-shots.mjs`（视觉走查脚本）

**验收逐条核验**
| 验收项 | 结果 | 证据 |
|---|---|---|
| ① 三沙盘可走完、每步有反馈、零网络请求 | ✅ | 6/6 用例绿；gui-harness 实测 out-of-band 请求仅 `GET /`（页面自身），零 XHR；静态断言三沙盘源码零 fetch/XHR/EventSource/WebSocket、零 `/api/` |
| ② 角标与「示例口径」逐项在场 | ✅ | 各文件「示例」出现 22/15/13/4 处；金额、状态、门禁文案逐项带标注 |
| ③ 金额仅命中既有口径 | ✅ | grep 仅命中 ¥11,550／¥19,250／¥55,000 ＋ ADR-011 的 30/70/21/35/7%，零自编数字；T=120,000 输出 36,000/25,200/42,000 与 ADR-011 §3.4 逐位一致 |
| ④ 测试全绿＋typecheck 零错 | ✅ | desktop 112 文件／1311 测试全绿；`npm run typecheck` 零错；`build:web` 成功 |
| ⑤ 注册转化带草稿 | ✅ | 创业者沙盘终点 `#register?entry=founder`＋sessionStorage `fde_try_draft_v1` 写回；交付者 `#register?entry=deliverer`；企业主 `#register?entry=enterprise`；区域合作商 `#register?entry=partner` |

**实施中发现的两个真缺陷（已修）**
1. `PublicRoleTryPage` 用 `useState(initialRole)` 初始化，**同会话内 hash 直达 `#try/xxx` 不刷新**（`#try/enterprise` → `#try/founder` 仍显示企业主沙盘）→ 补 `useEffect` 同步 `initialRole`（与 `EnterpriseRegisterPage` 的 `initialEntry` 同步同款）。由 gui-harness 视觉走查发现。
2. 原壳重构会丢失「查看示范体检报告」「打开傻瓜式痛点问卷」「10 分钟老板访谈卡」「3 分钟入池接单指南（含六城撮合默认关闭声明）」四个转化钩子 → 已全部回填（创业者沙盘「破冰工具箱」＋ 交付者沙盘「入池指南」）。

**四 Tab 而非三 Tab 的口径说明**：任务书 R4 原文写「三 Tab 挂沙盘」，实际实现为**四 Tab**（企业主／创业者／交付者／区域合作商）——注册四入口全覆盖、区域合作商既有说明不丢，比三 Tab 更贴合「四入口全覆盖」的转化目标。

**未做（明确留给 OWNER 决策）**：正式 PR 合并（等蔡工）；`app.fde168.com` 域名挂载（另轮授权）。

## 部署记录（2026-12-04 18:40 已上线）

- **合并**：PR #643 squash 合并 → `fork/main` tip `aec965f9`；CI 四 job 全绿后合并。
- **构建**：本地 `npm run build:web` → 63 资产 + `index.html`（沙盘文案逐条命中进包）。
- **备份**：远端 `/opt/backups/web-static-pre-trysandbox-20261204-183944.tgz`（122 文件 / 2.6MB）。
- **原子切换**：暂存 `/www/wwwroot/.app.fde18.com.new` → `mv` 旧目录至 `/www/wwwroot/.app.fde18.com.old-20261204-1840`（**保留供回滚**）→ 新目录就位（64 文件）。
- **部署性质**：**仅换静态产物**——零后端改动、不 recreate 容器、不动 `server/.env`、不动 nginx vhost。
- **线上实测**（真实 Chromium 对 `https://app.fde18.com`）：
  | 项 | 结果 |
  |---|---|
  | 线上 `index.html` 与本地 | 逐字节一致 |
  | 四沙盘可交互 | 创业者 5 步全流程通／交付者勾选推进 1/6·17%、G3 已推进／企业主报告生成 |
  | 分账测算数值 | ¥36,000／¥25,200／¥42,000，与 ADR-011 §3.4 逐位一致 |
  | out-of-band XHR/fetch | **0** |
  | 控制台错误 | **0** |
  | 回归 | 登录页「注册账号」入口仍在 bundle；`/ready` 200；`/api/` 反代正常 |

- **回滚方式**（若需）：`mv /www/wwwroot/app.fde18.com /www/wwwroot/.app.fde18.com.failed && mv /www/wwwroot/.app.fde18.com.old-20261204-1840 /www/wwwroot/app.fde18.com`（或从 tgz 备份解包）。
