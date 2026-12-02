# Ecosystem OS M3 — 角色工作台与伙伴自助运营 · 实施进度

**状态行**：**D-5 轮（候选 1＋2）已合并并活体部署完成（2026-11-24，PR #590 squash `1d2da122`＝fork/main 顶；2026-11-26 构建期偏差收敛归零，活体自 main 顶 `828d283d` 以仓内原版 Dockerfile 重建）**；候选 3–6 未排期（导师角色落法仍待拍板——矩阵 §7-2）。

---

## 一、D-5 轮：区域伙伴自助运营页 ＋ 派单收件箱三态分流（2026-11-24）

**拍板依据**：M2 批次四同日交互式 D-5＝①M3 候选 1＋2（伙伴页＋收件箱）——零角色新增零新角色体系；端策略＝伙伴 web 优先（桌面与 web 共用同一套 React UI，仓内零 Nginx 变更——vhost 属宿主动作，矩阵 §7-4 留待部署负责人）。

### 候选 1：伙伴自助运营页（`#partner/operations`）

| 面 | 内容 | 锚点 |
|---|---|---|
| 页面 | NEW `PartnerOperationsPage.tsx`——我的伙伴申请（列表＋详情展开＋自证申请表单）＋区域合作阶梯目录（含售卖闸状态徽标：目录可见 ≠ 可签约）＋我的运营待办（主体收敛只读区）；零新 CSS（复用既有 class） | `desktop/src/renderer/src/commercial/` |
| 接线 | 路由四件套（RouteKind union／parse／routeHash）＋App 渲染＋AppShell 导航项（「交付与商业」组，登录即可见——申请是当事人自证语义） | `routing/useHashRoute.ts`·`App.tsx`·`layout/AppShell.tsx` |
| 服务端 | 页面消费**全部既有端点**（`GET/POST /commercial/regional-partners` 本人收敛／`GET /regional-partners/<id>` 阶段注记派生／`GET /regional-partner-tiers` 阶梯＋`sale_gate_status`）——伙伴页面零新商业端点 | `commercial/routes.py`（既有） |

### 候选 2：派单收件箱三态分流（纯前端）

- `MyOffersPage.tsx`：平铺列表 → **四组分段**（临期待响应／待响应／已超时／已处理；空组不渲染）。NEW `INBOX_SOON_WINDOW_HOURS = 2`（**纯视觉阈值**——过期判定权威仍是服务端状态机 offered→expired，临期不参与任何接单/拒单可行性判定，B1 时间窗纪律不破）；OfferRow 动作区零改动。

### 服务端：`GET /api/v1/ops/todos/mine`（唯一新端点，+1 路由）

| 面 | 内容 |
|---|---|
| 主体收敛闭集 | `SUBJECT_SCOPED_DOMAINS = (automation_approval, api_confirmation, dispatch_offer)`——审批按 `requested_by_user_id`／AI 确认按 `OperationEvent.actor_user_id`（确认义务人＝发起人本人）／offer 按 `candidate_user_id`，**三域全部硬 FK** |
| meeting_todo 显式排除 | owner 是纪要内自由文本，无用户 FK，不可作主体口径（与「文本前缀不可作分层口径」同纪律）；模块头留痕＋静态钉 |
| 实现形态 | 四 collector 加 `actor_id=None` 可选参（None＝admin 全量视图**逐字节原行为零回归**）；投影/排序抽 `_project` 单一权威两视图共用 |
| 纪律 | 零 DDL／零写路径／零事件追加（WP-2 A4/A6 纪律沿袭）；无 admin 门但每人只见自己的条目，天然无越权面 |

### 验收证据

- **服务端**：NEW `test_ecosystem_m3_partner_inbox.py` **7 钉**（三域收敛两向／meeting_todo 排除＋admin 版在场证伪／域闭集 400／401／A4 只读快照／闭集字面＋路由单点静态钉／服务函数≡路由投影）；**变异四连全杀 fragment 级**（M1 闭集收编 meeting_todo→静态闭集钉／M2 路由主体过滤拆→收敛钉／M3 审批谓词翻转→收敛钉／M4 401 闸摘→401 钉）＋字节级还原复绿。定向：新钉 7＋M2 todos 30＋brief 30＋regional partners 回归全绿；mypy 基线 274 零新增；ruff 清。
- **桌面**：typecheck 零错；NEW `partner-operations.test.tsx` 3 例（三分卡渲染＋申请表单 POST 载荷／三态分组归属 with 断言）；dispatch-mine＋dispatch-page 既有回归 16 passed；桌面全量 vitest 见回执。
- **口径**：**573 路由／59 蓝图／172 表／102 迁移单头 `b8d2f6a0c4e8`**（inventory/route CSV 已刷新 +1 行 `GET /api/v1/ops/todos/mine`；archify candidate 换代 573＋finalize review-7 四闸＋preview 整页实拍）。

### D-6 按建议备件（同轮 docs）

NEW `docs/ecosystem-v1/m3/02-human-pilot-walkthrough-kit.md`＝人工首片试点走查手册（目标与判停线／三方人选位待蔡工亲定／七步分步脚本含预期与留痕／观察表字段激活）——**只备件不代办**（场次与人选归蔡工）。

## 二、待决与留账

| # | 事项 | 状态 |
|---|---|---|
| 1 | 候选 3（企业登录落点）／候选 4（我的商机页）／候选 6（学员训练入口） | 未排期（矩阵 §5 有估算）。**2026-11-25 OWNER 裁定：等 M1 人工待办第 1 条走查结果再定，现在不开候选 3–6 任何批次**；届时按实际卡点定范围与起草席 |
| 2 | 候选 5 导师训练队列 | **✅ 已拍板并完成（2026-11-29 交互式推荐项→同日实施，§三 回执）**：按矩阵 §7-2 建议组合落地（R1–R4＋`role_assignments` 兼任＋`package_access(role="audit")` 只读；零新角色枚举）；学员↔导师归属分配载体本期不落（平台队列诚实口径），归属分割留待后续轮 |
| 3 | web 伙伴端公网 vhost | 宿主动作，与部署负责人对齐（矩阵 §7-4）；可与注册闸公网动作合并做 |
| 4 | SMTP 真发信轮 | **✅ 完成（2026-11-29）**：蔡工亲填 QQ 通道七键 → 开闸验证＋真发测试邮件通过（§三 回执）；注册闸主开关仍关 404——发信通道启用条件虽已满足，开注册闸仍须蔡工逐项授权 |
| 5 | 注册面公网开闸 | **挂账等业务需要（2026-11-29 交互式推荐项）**——届时三步走＝①域名邮箱切换（蔡工拿 Zoho/企业邮凭据亲填）→②`app.fde18.com` 远端追平＋宿主清单（`FDE_REGISTRATION_ENABLED=1`＋`FDE_REGISTRATION_RATE_FAIL_CLOSED=1` 公网必设＋限流=10＋`FDE_PUBLIC_BASE_URL`）→③公网验收（注册→收信→点链接→登录）；闸关期间注册面维持 404。域名邮箱同拍板「开闸前再切」 |

---

## 开工拍板与收口补录（2026-11-24，协调席盘点轮）

**P1 拍板（交互式选择题四项全推荐项）**：
1. **M3 候选 1＋2 同轮开工批准**（范围/预算/验收草案见决策单②：`05_AI方案/EcosystemOS_决策单_M2遗留收敛与M3开工_呈P1_20261124.md`）；
2. **BLOCKED 清理**：optimization O-04（UX P0）／O-05（N1 关窗）两条过时行销项；O-01 与 goal-regtrial B1/B2/B3 合并为单一「发信通道与公网注册开闸」待决项（随本轮 PR 落 `docs/optimization/BLOCKED.md`）；
3. **O-01 维持挂账本轮不启动**（SMTP 真凭据带外另行提供；AI 不代持凭据不入库）；
4. **D-3 DIFF-09 实签维持待业务＋财务**（方向预拍板「披露改写为落库口径」在案，材料随取）。

**收口核查（本会话对 staged 快照的只读符合性核查，全过）**：
- 范围符合 D-5：候选 1＝`GET /api/v1/ops/todos/mine`（主体收敛只读变体）＋`PartnerOperationsPage`（三分卡＋申请表单）；候选 2＝`MyOffersPage` 四组分流（临期/待响应/已超时/已处理，`INBOX_SOON_WINDOW_HOURS=2` 字面导出，过期判定权威＝服务端状态机——B1 纪律写明）；
- **申请表单越权核查**：POST 打的是既有 `apply_regional_partner_route`（免费当事人自证动作，require_auth）——非 admin 面，不越权；
- 服务端投影：三域硬 FK 主体收敛（审批=requested_by／确认=actor／offer=candidate）、`meeting_todo` 显式排除（owner 自由文本无 FK 不可作主体口径）、`_project` 投影单一权威抽出、admin 全量视图显式传 `None` 零回归；
- 口径：572→**573** 路由（+1 `todos/mine`），inventory/route CSV/archify 已刷；
- 测试：服务端 7 例（主体三域收敛／meeting 排除／闭集拒绝／401／零写副作用／闭集字面钉＋路由单点／collect≡路由投影）＋桌面 3 例（三分卡＋申请载荷＋四组分流）。

**收口补强（本会话）**：
- **引用闭集钉再换代**（#581 家族第二次）：M3 伙伴页消费 `/todos/mine`（含 `/todos` 子串）⇒ WP-5 的「闭集＝{OpsBriefPanel}」按设计转红 ⇒ 换代为**许可面闭集** `DESKTOP_OPS_PANELS`＝{admin 呈现面板, 伙伴运营页}（新消费点必须显式登记）；briefs 钉保持单点语义（伙伴页不消费 briefs，未来要生成简报须显式扩闭集）。**三向变异全杀**（未登记第三调用点／许可面引用抽走／briefs 闭集未扩先引用）＋字节还原复绿。
- 定向 68 passed（m3 7＋m2 ops 17＋brief 9＋cards 30）＋桌面定向 8 passed＋typecheck 零错＋mypy 274 零新增＋ruff 清。

**流程教训（第二次同族）**：跨端引用面钉是「活清单」——每加一个桌面消费点都会转红，这是设计行为；新消费点的实施轮必须**同步登记闭集**并跑引用面扫描类钉（#581 教训的复利：本次在本地定向跑出，未进 CI）。

## 三、合并与活体重部署回执（2026-11-24 晚）

**合并**：PR **#590** squash `1d2da122`＝fork/main 顶（CI 四 job × 双 run 全绿；分支 `feat/ecosystem-m3-partner-inbox` 与隔离树 `fde-wt-ecosystem-m3` 已清；origin 上游零触碰）。

**活体重部署三验全绿**（2026-11-24 晚，从 main 顶重建）：
- 活体 `url_map` non-static＝**573**（572→573，本轮 +1 `GET /api/v1/ops/todos/mine`）／蓝图 59 ≡ inventory 口径真身；
- 容器内 `alembic current`＝`b8d2f6a0c4e8 (head)`（本轮零迁移，升级 no-op）；
- 三镜像 ID 逐位一致＝本席构建 `c0522cced0ef`（aliyun shim 单构建三次 tag）；★**21:06 收口席等价重建覆盖**＝Windows 宿主预下 68 wheels＋临时 Dockerfile `--no-index` 离线安装（同 CDN 拥塞家族绕行、路径不同：wheels 离线 vs aliyun shim），活体三容器现跑 **`706940af2635`**（单构建 tag×3）——两镜像同为 `1d2da122` 的 `server/` 代码（pip check 无损／lock 67 包 missing NONE／关键导入 OK）＝运行时等价；**收口席 21:1x 三验复测全绿＋本席对 `706940af` 复跑 HTTP 探针全过**（todos 401／todos/mine 401／briefs/generate 401／dispatch 401×2／ready-live 200）；migrations 挂载源＝主树 `/mnt/d/test/fde-workbench/server/migrations`；三容器 healthy。**镜像 ID 属时点值，以活体 `docker inspect` 为准（当前 `706940af2635`）。**

**部署态验收判据全过**（容器内 HTTP 探针）：`/api/v1/ops/todos` GET ⇒ 401／**`/api/v1/ops/todos/mine` GET ⇒ 401**（本轮新端点：路由在场＋鉴权闸生效）／`/api/v1/ops/briefs/generate` POST ⇒ 401／dispatch profiles 两入口 ⇒ 401／ready-live ⇒ 200。部署态简报分层探针（probe_brief_v3）＝`by_data_origin` 分层在位、`- 交付包：drill accepted 4`＋`- 派单 offer：drill accepted 4` 在场、来源 token 闭集、旧未分层声明退役、funnel 三层嵌套形状（批次四回执口径复测过）。

**桌面交付物（DoD 补齐）**：正式便携包 **r61**（`蔡工FDE-0.3.0-便携版-r61`，asar sha256 `f3d88767b74fa30e1c0d805cf69d128f4b37d8099b19337c7cf5663b374b1e10`；`0.3.0-r61` 正向 1／`0.3.0-r60` 反向 0，python bytes.find＋GNU grep 双证；本轮 marker「伙伴运营」「临期待响应」「我的运营待办」「ops/todos/mine」全正向命中，r60 特征「生成运营简报」保留＝回归确认；EBUSY 句柄锁按 r51 先例以独立输出目录 `release-r61` 绕行；r60 包目录已被清理，反向验证以登记 sha256 `8f14fd87…` 差异替代逐字节比对）。三源 bump：RELEASE-COUNTER＝61＋`desktop/package.json`＋`fde-web-bridge.ts`。

**部署排障留痕（PyPI/debian CDN 晚高峰拥塞家族）**：晚间部署窗口撞跨境 CDN 拥塞——`files.pythonhosted.org` 与 `deb.debian.org`（同为 fastly）实测 40–60 kB/s 且长连接**静默断连**（pip/apt 各挂死一次：进程零 TCP 零 CPU 不超时；首例 37 分钟「假挂真慢」被误杀，第二例由「日志停滞 5 分钟＋pip 零 TCP＋脚本仍在跑」三信号守望判中）。**处置＝构建期临时 shim Dockerfile**（不入仓，差异仅两处：apt 源 sed 至 aliyun＋`ENV PIP_INDEX_URL=aliyun pypi 镜像`；镜像实测 8.76 MB/s ≈ 200×），直构单镜像 tag×3 后走原链 recreate→alembic→三验→探针。**该 shim 属构建期偏差，运行时行为与原版 Dockerfile 产物一致；网络健康窗口可用原版 Dockerfile 重建收敛（可推翻）。**并发会话（收口席）的重复部署线（`redeploy_m3.sh`＋`server/wheels/` wheelhouse）与本线同时撞同款拥塞：其 compose build 卡死后改道 **Windows 宿主预下 68 wheels＋临时 Dockerfile `--no-index` 离线安装**，21:06:35 build＋recreate 完成＝活体被其等价镜像 `706940af2635` 覆盖（其重建时未知本线在途，非抢收口）；两轮构建同为 `1d2da122` 代码运行时等价（pip check 无损／lock missing NONE），两席各自三验＋HTTP 探针全绿。`.tmp-deploy/` 与 `server/wheels/` 留痕归收口席处置。

**收口席补注（2026-11-25）**：`.tmp-deploy/` 与 `server/wheels/` 已于 11-24 清除。活体镜像 `706940af2635` 经 `docker history` 实查，相对仓版 Dockerfile 少一步 `pip install --upgrade pip`、多一层 94.1MB 的 wheels，且无构建提交标签；上段所称「等价」指依赖集合与 `requirements.lock` 一致（容器内 `pip check` 通过），不指逐层相同。下次因 `server/` 改动按仓版 Dockerfile 重建即收敛。

**收敛复测补注（本席，2026-11-25 非高峰窗口；OWNER 指令「仍拥塞则停手留痕不硬跑」）**：PyPI 直连三采样判决**仍拥塞，健康窗口未至**——宿主侧 `--max-time 25` 精测 **127 kB/s**（同款 4.7MB 轮 25s 未拉完）；WSL 侧 15s/20s 两探亦未拉完，且 20s 探的前置元数据请求先静默挂起约 3 分钟（同款静默断连签名）；同刻镜像对照 aliyun 5.2／tuna 4.5 MB/s 健康（直连差约 40×）⇒ 按家族判据「宿主同慢＝上游拥塞」判定上游仍未恢复。**本轮零构建零 recreate，活体零触碰**；shim 收敛重建继续留待健康窗口（复测配方＝直连 20–25s `--max-time` 单轮精测＋镜像同轮对照，判停线＝直连低于镜像一个量级；后续仍按本段原案：健康窗口一条原版 `docker compose build` 即收敛）。

**收敛归零回执（2026-11-26 健康窗口，协调席通报口径三点执行）**：①判停线自测**过**——直连 2.41 MB/s（4.7MB 轮 1.97s 完）vs 同刻镜像 aliyun 11.3／tuna 10.5 MB/s（同量级，差 4–5 倍 ≪ 判停线一个量级；比 11-25 拥塞带 127 kB/s 改善约 20 倍）⇒ 动手；②仓内**原版 Dockerfile** 从 main 顶 `828d283d` compose build 三镜像 **94 秒完成 rc=0 零 stall**（三信号守望在场全程未触发）；③镜像内 lock 一致性（recreate 前一次性容器，不碰活体）＝pip check 无损／lock 67 包 **MISSING=NONE**（extra 仅 fde-api 本体＋pip＋psycopg-binary，与既有等价构建同轮廓）／关键导入过＋`fde_api.templates.selection` 在场（**#593 服务端修复随轮进活体**）且镜像内 url_map 已＝573；④recreate→healthy（~15s）→`alembic upgrade head` **no-op**（本轮零迁移）→三验全绿＝url_map **573** non-static／蓝图 59／容器内 `alembic current`＝`b8d2f6a0c4e8 (head)`／三镜像逐位 MATCH＝**api `4dfe181143f2`·worker `6691ec8acb71`·scheduler `05c3fdaacbf1`**（现值）／migrations 挂载源＝主树；⑤HTTP 判据全过＝todos 401／todos/mine 401／briefs/generate 401／dispatch profiles **GET 两入口**（`/api/v1/dispatch/profiles`＋`/me`）401／ready-live 200（注记：`/api/v1/admin/dispatch/profiles` 为 POST-only 面，GET 得 405＝路由在场方法不符，判据口径是两个 GET 入口）；⑥部署态分层简报探针全过＝`- 交付包：drill accepted 4`＋`- 派单 offer：drill accepted 4` 在场、来源 token 闭集、funnel 三层嵌套形状。**构建期偏差（aliyun shim 两行偏差＋收口席 wheels 层）自此双双退役归零；活体代码基线 `1d2da122`→`828d283d`（#594–#596 纯 docs/scripts 不进镜像）；桌面零改动，r61 不重打包；零发信零扣费零签约零售卖闸变更。可选项 `FDE_REGISTRATION_IP_DAILY_LIMIT=10`（#596 挂账）未经蔡工明示保留未落。**

**活体收敛 611cbde8·停手留痕 ＋ 限流实数落配置（2026-11-26 晚，协调席通报·蔡工已确认默认项）**：①活体收敛 **#598**（`611cbde8`，S-13 快照 ETag 补接线，`server/` 面恰四件＝ontology_client＋ontology_mock＋service＋新测试，零迁移零路由）——晚间窗口判停线自测**命中**：直连 ≈20 kB/s 量级（同款 4.7MB 轮 20s 仅 ~474KB 进度被 `--max-time` 中止）vs 同刻镜像 aliyun 5.1／tuna 2.7 MB/s（差约 2 个量级）⇒ **按令停手留痕不硬跑**（零构建零新镜像，活体三镜像维持 `4dfe181143f2`·`6691ec8acb71`·`05c3fdaacbf1`、代码基线仍 `828d283d`）；收敛改判下一健康窗口（判停线照旧：直连精测进镜像一个量级内才动手）。②**限流实数落配置完成**＝部署态 `server/.env`（不入 git）追加 `FDE_REGISTRATION_IP_DAILY_LIMIT=10`（蔡工 11-17 拍板试点实数；代码缺省 20 不再兜底）→ env-only recreate（镜像不变）→ healthy ~10s → 容器内 `printenv` 复验＝**10** → 注册闸复测 POST/GET `/api/v1/registration/enterprise` 均 **404**（闸仍关，零行为变化）→ 三镜像 ID 逐位不变／容器内 `alembic current`＝`b8d2f6a0c4e8 (head)`／url_map **573**／ready-live 200，三容器 healthy。

**活体滞后六 PR 收敛归零（2026-11-29 晨，对比差距分析协调席 sess_bf9c4067 指令·P1 拍板 1A「启动工程席探测重建」）**：基线现势＝fork/main 顶 `320f28b0`（#609 G8 重评机械闸），活体滞后六服务端 PR（#598／#603／#605／#606／#607／#609），口径 **577 路由／59 蓝图／173 表／104 迁移单头 `f6e9c3a1d7b4`**。①判停线自测**过**＝WSL 直连 **1.95 MB/s**／宿主 **2.28 MB/s**（同款 4.7MB 轮 2 秒级拉完）＋pypi json api 可达 ⇒ 放行；②仓内**原版 Dockerfile**（零偏差口径：无 shim 无 wheels 预置）从 `320f28b0` 重建三镜像 **30 秒 rc=0 零 stall**（缓存高命中，三信号守望未触发）；③lock 一致性＝pip check 无损／lock 67 包 **MISSING=NONE**（extra 仅 fde-api＋pip＋psycopg-binary）／镜像内 url_map 已 577；④recreate→healthy ~15s→**两条新迁移真实执行**＝`b8d2f6a0c4e8→c1a4e7b3d9f2`（project_ontology_roles 建表）→`f6e9c3a1d7b4`（fde_profiles capacity 四列＋FK）→容器内 `alembic current`＝`f6e9c3a1d7b4 (head)`＋DB 级证（表 PRESENT／四列全在／alembic_version 行＝`f6e9c3a1d7b4`）；⑤三验＝url_map **577**／蓝图 59／三镜像逐位 MATCH＝**api `c99e9b4bfefd`·worker `771e499feb7f`·scheduler `71660384df99`**（现值）／migrations 挂载源＝主树；⑥HTTP 判据＝todos 401／todos/mine 401／briefs 401／dispatch profiles GET 两入口 401／ready-live 200＋分层简报探针全过（drill accepted 4 两行＋闭集＋嵌套形状）；⑦新核验点＝capacity-evidence 路由在案（url_map 单点＋GET 405／**POST 401**＝路由存在＋鉴权闸，零写真数据）＋**ETag 校验静态在场证**（ontology_client etag 21 hits／snapshot_integrity 三文件在场）＋**G8 重评闸静态在场证**（gate_service note 21 hits／409 六处）；⑧`server/.env` 零触碰（SMTP 七键仍缺、限流＝10 与注册闸 404 复验不变）。

**SMTP 真发信轮·开闸验证＋真发通过（2026-11-29，2026-11-24 授权圈定的唯一已授权项）**：①蔡工**亲手填**部署态 `server/.env` 七键（QQ 通道＝smtp.qq.com:465 隐式 TLS，FROM＝其 QQ 邮箱、落在域根 qq.com 内；值不入仓不入库，AI 仅持键名在场性检查〔8 键布尔全对：ENABLED=1／SES=0／PORT=465／其余五键非空〕）；②验证链＝recreate api→healthy→`resolve_channel`＝**smtp**（`smtp_enabled=True / ses_enabled=False`——两通道互斥 fail-closed 未触发）→经五闸（开关→幂等→抑制→限额→发信域）`send_email` **真发成功**＝`{'action':'send','message_id':'<179595527194.132.13671670628817463838@qq.com>'}`（TLS 加密直连 smtp.qq.com:465 认证通过、QQ 服务器受理）→ready-live 200→**蔡工收件箱确认「收到了」**；③备件修正留痕＝`smtp_gate_verify.sh` 首跑撞 `send_email` 形参契约——service.py:96 签名要真 `Session`（内部 `.scalars`），传 scoped_session 本体即 `AttributeError`，修＝`with app.app_context(): session=db.session()`（与生产调用方 registration/service.py:396 同款传路由层 Session；scoped_session 家族教训第二数据点）；④部署态语义变化＝**发信通道启用条件自此满足**（注册闸三条件之二），但 `FDE_REGISTRATION_ENABLED` 仍缺省关＝注册面维持 404（当场复测），开注册闸须蔡工逐项授权＋公网根地址第三条件另计；⑤除注册验证邮件外当前无其他发信消费方，本轮零扣费零签约零售卖闸。

**候选 5 导师训练队列·实施完成（2026-11-29，同日交互拍板「按矩阵 §7-2 开工」的当轮实施）**：①**零新角色枚举**——`commercial/mentor_service.py` 身份判定单一权威＝（主分层 R3 ∨ 现行 R3 兼任行〔T4 载体：生效区间＋书面依据〕）∧ 认证已过（未认证不得带学员）；admin 无隐式导师身份（事实齐备仍 403，治理面另有入口）；②**队列两段只读零 DDL**——学员段＝现行 mentoring 培训权益行（平台陪跑队列，学员↔导师归属载体本期不落的诚实口径）；教学案例段＝本人 **audit 席位**授权的交付包经 `serialize_package_whitelist` 十二字段白名单投影（§9.2 纪律②显式直出；delivery 等其他席位授权不进导师队列，「只见自己」由授权行天然保证）；③路由 +1＝`GET /api/v1/commercial/mentor/queue`（挂 commercial 蓝图，不进 api_catalog＝人工工作台面），非导师 403 `mentor_required`；桌面 NEW `MentorQueuePage.tsx`（`#mentor/queue`，交付侧导航入口；403 呈空态指引零新 CSS）；④测试＝服务端 NEW 16 钉＋**四变异全杀**（资格闸／承载事实／audit 过滤／admin 闸——admin 闸变异首轮幸存暴露覆盖缺口，补「admin 事实齐备仍 403」负例后杀灭；字节级还原复绿）＋桌面 3 例＋导航 55 例无回归＋mypy 274 基线零新增；⑤口径推进＝**577→578 路由**／59 蓝图／173 表／104 迁移单头 `f6e9c3a1d7b4` 不变（零迁移）；inventory/route CSV/candidate.json 刷新＋archify finalize review-10 四闸＋preview 整页实拍全过；⑥隔离树施工纪律全程（`fde-wt-ecosystem-m3c5`＋专属测试库 `fde_workbench_m3c5_test`；主树除本文件同步外零触碰）。明确不做＝零扣费零发信零签约零售卖闸；`#simulation` 既有权限尺零触碰（founder 3 模拟＋1 陪跑维持）；学员归属分割留待后续轮。

**B1 人工首片·备件完工轮（2026-11-30，只备件不代办）**：NEW `scripts/verify/verify_pilot_walkthrough_prep.py` 三子命令——`preflight`（只读：ready/live／注册闸 404／售卖闸 closed／模板种子／可选账号在位核对）／`seed-accounts`（伙伴位 viewer＋交付位 fde_engineer 两账号走既有 `POST /api/v1/users`；admin 位＝蔡工本人不代建；临时密码 stdin 不落 argv）／`seed-drill`（每轮独立项目走商业前置链〔立项 FDE_DISPATCH→机会主体→方案→报价→成交回填→claims×11→签字件〕→ drill 包〔`data_origin` 显式声明〕→ publish+offer 给交付位 → **不接单**，留手册步骤 5 给真人）；前置链复用 `verify_order_to_delivery_e2e.py` 常量与 HTTP 辅助（import 单一真身防漂移）；手册 §3 前置＋§5「备件速用」同步换代。★**临期组诚实边界**＝assign 响应窗创建时固定 24h（`DISPATCH_CONSTANTS`，创建 API 不开放覆写）⇒ API 面无法当场造「临期」——临期素材＝走查前一日造蜂自然呈现（22h+），当天再跑一轮作「待响应」组。脚本干跑自检（编译／--help／缺参校验／活体不可达友好报错）；**活体实跑留待蔡工回填场次后授权执行**（写面动作纪律）。零服务端代码零迁移零路由＝口径 578/59/173/104 单头 `f6e9c3a1d7b4` 不变。

**首个导师开通·操作指引（2026-11-30 备件；运营数据动作，AI 只备指引不代做）**：活体现无任何导师身份行——开通＝admin 两步（均密码双闸，桌面商业面板等价操作亦可）：①**承载**二选一——主分层 `POST /api/v1/admin/commercial/users/<user_id>/role`（body `{role:"R3", confirm_password}`）或兼任行 `POST /api/v1/commercial/role-assignments`（body `{user_id, commercial_role:"R3", valid_from, valid_until, source_uri, content_hash, confirm_password}`；书面依据指针＋sha256 指纹，同角色区间重叠 409）；②**资格**——`POST /api/v1/admin/commercial/users/<user_id>/certification`（body `{certified:true, source, confirm_password}`）。两步齐后该账号 `GET /api/v1/commercial/mentor/queue` 即 200（或桌面 `#mentor/queue` 出队列两段）；仅完成其一步时仍 403 `mentor_required`（身份判定两事实缺一不可）。学员段演示数据＝`POST /api/v1/admin/commercial/users/<学员>/training`（item_type=`mentoring`）。

**r64 便携版 asar 五证补录（2026-11-30，协调席转呈 P1 授权）**：对 `release/蔡工FDE-0.3.0-便携版-r64` 归档包重跑 r63 同款五证双验——①asar sha256＝`3216181cedb605e9585365a6de9193f3ce092b2495cfde8b894239bbc7562574`；②marker 正向＝「导师队列」4／「当前账号不是导师」1／「陪跑学员」3／「教学案例」3／`0.3.0-r64` 正向 1；③新包内 `0.3.0-r63` 反向零命中；④旧 r63 包对新串 `0.3.0-r64` 与「导师队列」反向均零命中（r63 归档包 sha256 与 CHANGELOG r63 节登记逐位一致＝两归档包均未动过）；⑤grep -a 与 python bytes.find 双证同值。CHANGELOG r64 节「随部署回执补录」自记就此销账（补录探针 `D:\test\_fde_tmp_scripts\r64_asar_five_evidence.py` 留档）。

**注册漏斗两处体验缺口（2026-12-01，行动清单③④转落地，#617 squash `5bc83726` CI 八绿）**：③邮箱验证落地提示＝web 端 `/verify-email` 结果页方案（邮件链接是后端 `registration/service.py:387` 构造的路径契约，只有结果页接得住；`main.tsx` 桥接＋`VerifyEmailPage` 三态＋token 卫生三不各有单测钉）；④USCC 字符集预检＝照抄 `quota_service.py:45,68-80` 单一真身（校验位 mod-31 留后端），`commercial/uscc.ts` 共享实现闭合注册页＋企业空间两处。桌面全量 1297 passed＋typecheck 零错；零迁移零后端零契约变化。补录：CHANGELOG #617 节与本行随 12-03 洁癖收尾轮补齐（合并时遗漏，DoD 欠账自纠）。

**COORDINATION**：并发会话（收口席）对本席 staged 快照完成核查＋钉换代收强（`DESKTOP_OPS_PANELS` 许可面闭集）并以同一 PR #590 合入，P1 四项拍板（M3 同轮开工批准／BLOCKED 清理／O-01 维持挂账／DIFF-09 维持待业务＋财务）随轮留痕（见「开工拍板与收口补录」节）。
