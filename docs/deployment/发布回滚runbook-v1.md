# 发布回滚 runbook v1（H-06：回滚安全口径）

> **性质**：发布异常时的回滚操作口径。**本 runbook 是唯一权威**；与任何历史文档冲突以本文为准。
> **来源**：三仓基线审计 §〇 H-06（2026-12-03）＋蔡工拍板「①改 no-op ＋ ②runbook 都做」。
> **一句话**：**禁止 `alembic downgrade`；回滚＝快照恢复＋重新指向**。

---

## 0. 为什么禁止 downgrade（背景，30 秒版）

- 迁移链的 downgrade 是**开发期往返工具**，不是发布回滚手段：尾部迁移删列、中部大量 drop_table，**数据不可恢复**。
- 实证：`e3f1a2b4c6d8`（users.is_platform_user）的 downgrade 曾直接删列，而运行期代码 3 处引用该列（`auth/models.py`、`orgs/isolation.py`、`registration/service.py`）——`downgrade -1` 后应用立即 `UndefinedColumn` 500，**回滚比不回滚更糟**。
- 处置（2026-12-03 拍板①）：该迁移 `downgrade` 已改**分环境形态**——生产环境 no-op（保留列），测试环境保留删列（迁移往返 `downgrade→upgrade` 是 test_migrations 可重放性契约，沿 `migrations/env.py` transaction_per_migration 同款 test-env 分形态先例）。生产 no-op 是安全垫，**不是**回滚授权；其余迁移的 downgrade 仍然是破坏性的。

## 1. 回滚决策树

```
发布异常
├─ 应用层异常（代码/配置错，schema 无恙）
│   → 把 api/worker/scheduler 重新指向前一版镜像 tag（docker compose up -d
│     --force-recreate，镜像回退，不动数据库），按「回退目标镜像归属声明」核对。
├─ 数据库迁移已执行且异常
│   → 【禁止 alembic downgrade】
│   → 快照恢复：回滚到发布前最近一次数据库快照（PITR/全量恢复，见 §3），
│     然后旧版镜像重新指向恢复库，容器内核对 alembic current == 发布前 head。
└─ 数据未损、只是迁移不合预期
    → 【前滚修复】：写一条新迁移纠正（迁移只增不改历史），不以回滚代替修复。
```

## 2. 快照恢复步骤（唯一回滚路径）

1. **停止写面**：`docker compose stop worker scheduler`（api 保留只读）。
2. **恢复快照**：用发布前最近的数据库快照恢复到**新库**（不在原库上就地覆盖，保留现场）。
3. **核对版本**：恢复库内 `alembic current` 必须等于**发布前 head**（`server/migrations/versions/` 现算：revision 集减 down_revision 集）。
4. **重新指向**：改 `server/.env` 的 `FDE_DATABASE_URL` 指向恢复库（或恢复库顶替原库别名），`docker compose up -d --force-recreate api worker scheduler`。
5. **三验**：①容器内 `alembic current`＝发布前 head；②`ready`/`live` 探针 200；③用演练账号登录并读取一条业务数据。
6. **留痕**：把「异常时间/回滚时间/快照位次/恢复库 head」写进事件记录（**记录不许倒填**）。

## 3. 快照从哪里来（前置条件）

- 发布前必须存在**可恢复的数据库快照**（pg_dump 全量或 PITR base+WAL），且**恢复演练过一次**才算数——没有演练过的备份不算备份。
- 快照保留策略与恢复 RTO/RPO 归运维口径（放量前验收项，audit §十 已登记为未覆盖域）。

## 4. 明确禁止项

- ❌ `alembic downgrade`（任何参数、任何环境，包括「只退一步」）。
- ❌ 手工 `DROP COLUMN`／`DROP TABLE` 代替迁移（现场破坏，无法对账）。
- ❌ 在原库上就地恢复覆盖（先留现场）。
- ❌ 倒填演练/回滚记录时间。

## 5. 演练记录（H-06 判据留证）

> 判据：独立栈演练后「能启动、能读用户、能登录」。**记录不许倒填**——以下为 2026-12-03 实际演练输出（goal-audit R1，独立一次性 PG 容器 `audit-h06-drill`，宿主端口 127.0.0.1:15543，库 `fde_workbench_drill`，与活库/测试库完全隔离；演练后容器即删）。

| 步骤 | 时刻（UTC） | 结果 |
|---|---|---|
| `alembic upgrade head`（head＝`e3f1a2b4c6d8`，本分支基线） | 2026-12-03T13:56:39Z | 全链 105 revision 升完，`alembic current` = `e3f1a2b4c6d8 (head)` |
| 种用户 `drill.admin`（argon2 哈希） | 13:56–13:57 | users=1 |
| **`alembic downgrade f6e9c3a1d7b4`**（穿过 `e3f1a2b4c6d8` 的 no-op downgrade） | **2026-12-03T13:57:49Z** | 迁移执行成功；**`users.is_platform_user` 列保留在场**（修复前此处即删列 → 应用起即 500） |
| `SELECT username FROM users` | 13:57:49Z | `drill.admin`（能读用户） |
| `create_app` + `POST /api/v1/auth/login`（独立栈启动） | **2026-12-03T13:58:34Z** | **200**，登录成功 |
| `GET /api/v1/auth/me`（Bearer） | 13:58:34Z | **200**，`drill.admin` |

**演练结论**：downgrade 穿过 `e3f1a2b4c6d8` 不再删列；应用能启动、能读用户、能登录——H-06 判据达成。再次强调：这是「no-op 安全垫生效」的证据，**不是对 downgrade 的授权**（§4 禁止项不变）。
