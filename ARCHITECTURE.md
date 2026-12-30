# 架构说明（ARCHITECTURE）

> 写给第一次读这个仓库的人：它由哪几层组成、一次任务怎么走、为什么这样设计。
> 部署/运维见 [DEPLOY.md](./DEPLOY.md)；启动步骤见 [README.md](./README.md)。

## 1. 四层 + 观测

```mermaid
flowchart LR
    B[浏览器] -->|":8080 /api"| N[nginx]
    N -->|"proxy_pass /api/"| A[FastAPI API]
    A -->|"[服务端] 认证 · RBAC · RLS · 限流"| A
    A -->|INSERT task pending| DB[(PostgreSQL)]
    A -->|LPUSH| Q[(Redis 队列)]
    W[worker ×3<br/>独立进程] -->|BLMOVE| Q
    W -->|"claim · 进度 · 终态"| DB
    A -->|"SSE /tasks/events"| B
    A -->|"GET /tasks/{id}/result"| B
    P[Prometheus] -->|"scrape /metrics"| A
    P -->|"scrape :9101"| W
    G[Grafana] --> P
```

| 层 | 技术 | 代码 | 职责 |
| :-- | :-- | :-- | :-- |
| **前端** | React · Vite · nginx | `frontend/` | 登录 · 建任务 · 实时进度 · 下载；nginx 把 `/api/` 反代到 backend（同源，不用 CORS） |
| **API** | FastAPI · SQLModel | `backend/app/` | 认证、授权、参数校验、写 task、入队、SSE、下载、admin |
| **Worker** | 独立进程（`python -m app.worker_main`） | `backend/fastapi_async_lib/` + `app/core/` | 领任务、执行插件、写进度 / 终态、重试、租约 |
| **数据** | PostgreSQL · Redis | `backend/alembic` · `app/models.py` | DB = 真相；Redis = 队列 + 进度通知 + 限流 + me 缓存 |
| **观测** | Prometheus · Grafana | `observability/` | `/metrics`、任务吞吐 / 积压看板 |

入口：应用 `:8080` · Grafana `:3001` · Prometheus `:9090`（`docker-compose.prod.yml` 只暴露这三个）。

## 2. 一次任务的数据流

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant N as nginx :8080
    participant A as API
    participant D as PostgreSQL
    participant R as Redis
    participant W as worker
    B->>N: POST /api/tasks/ + Bearer JWT
    N->>A: POST /tasks/
    A->>A: get_current_user · RLS · 限流 · 幂等键
    A->>D: INSERT task (status=pending)
    A->>R: LPUSH queue:tasks
    A-->>B: 202 {task_id}
    W->>R: BLMOVE queue:tasks → queue:processing
    W->>D: UPDATE pending→running（条件更新）
    W->>D: progress 30 → 70 → 100
    W->>D: status=done · result_path
    W->>R: LREM queue:processing
    A-->>B: SSE /tasks/events（1s 轮询 DB → 按 tenant fanout）
    B->>A: GET /api/tasks/{id}/result
```

### 2.1 提交

1. 浏览器 `/api/tasks/` → nginx → `backend:8000/tasks/`（**同源**：`/api` 前缀被剥掉）。
2. `get_current_user` 解 JWT（HS256）；查 user，比对 **`ver` claim = `users.token_version`**（不一致 → 401）。
3. `get_session` 把 `tenant_id` 写进 `db.info` → `after_begin` 监听器 `SET LOCAL` → **PostgreSQL RLS** 按租户隔离。
4. **限流**（Redis token bucket，per tenant：`RATE_LIMIT_RATE` / `RATE_LIMIT_BURST`）→ 超了 429 `rate_limited`；队列长度 ≥ `QUEUE_MAX_LENGTH` → 429 `queue_full`。
5. 可选 **`Idempotency-Key`**：同租户同 key 且同 payload → 返回原 `task_id`；不同 payload → 409 `idempotency_conflict`（唯一部分索引兜底）。
6. `INSERT task`（`status=pending`，`tenant_id`…）→ `commit`。
7. `await submit_task_to_queue(task)`：`LPUSH queue:tasks` 成功 → `task.enqueued_at = now` → commit（失败：`enqueued_at` 保持 NULL，由 `rescan_unenqueued` 周期重投）。
8. 返回 `{"task_id": …}`。

### 2.2 worker 领任务

- `RedisQueueManager`：`BLMOVE queue:tasks → queue:processing`（**取走不删**，进「在途」列表，`task_done` 才 `LREM`）。
- `_claim`：**条件更新** `pending → running`（跨进程唯一裁判；抢不到就跳过）。
- 记借约：`lease_registry` + `lease_owner`；**heartbeat 每 3s**，**lease 8s**（`HEARTBEAT_SECONDS` / `LEASE_SECONDS`）。
- `_execute` → `task_runner`（app 的 `TaskAdapter` → 插件 runner），插件写 `progress` / `message` / `result_path`。
- 终态：状态机 `running → done`，`commit` 后调 **`on_task_finished("done")`**（app 注入的回调 → `task_finished_total.inc()`）→ `task_done()`（从 `processing` 移除）→ 释放租约。

### 2.3 失败 · 重试 · 崩溃恢复

- 插件抛异常 → `RetryPolicy`（`RETRY_MAX_ATTEMPTS=3` · base 5s · max 60s · jitter）→ 写 `next_retry_at`，`retry_loop` 到点重投。
- 达上限 → 终态 `failed` + `on_task_finished("failed")`。
- **租约过期**（worker 挂了）→ `reclaim_loop` 把 `running` 回收为 `pending` 重投。
- `enqueued_at IS NULL` 的 pending → `rescan_unenqueued` 重投。
- ⇒ 语义是 **at-least-once**：同一任务可能被跑多次 → 业务侧靠 **按 task id 覆盖写** + 幂等键，不依赖“只跑一次”。

### 2.4 进度（SSE）

- `GET /tasks/events`（要 JWT）→ `progress_bus.register(tenant_id)` 建一个队列，SSE 流式返回。
- **backend 的 `poll_loop` 每 1s**：`SELECT … WHERE updated_at >= last_ts` → 和上一轮快照 diff → 变化 → fanout 给该租户的订阅者。
- **DB 是真相**：事件只是“通知去刷新”；断线重连后前端先拉快照再续流。

### 2.5 下载 · 取消 · 管理

| 动作 | 接口 | 要点 |
| :-- | :-- | :-- |
| 下载结果 | `GET /tasks/{id}/result` | RLS 查 task；`done` 且有 `result_path` → `FileResponse` |
| 取消 | `DELETE /tasks/{id}` | 状态机 → `cancelled`；worker 协作式（提交前检查） |
| 上传 | `POST /tasks/upload` | 文件名落盘 → `file_path` 给后续 Process/Archive 用 |
| 管理员 | `/admin/tasks` · `/admin/users/{id}/role` · `DELETE /admin/users/{id}` | 改 role / 改密码 → `token_version += 1` → 旧 JWT 立即 401 |

## 3. 模块地图

```text
backend/
  app/
    routers/        auth.py · tasks.py · admin.py
    core/           config · db · deps · errors · security · engine
                    retry · lease · progress_bus · metrics · logging_config
                    ratelimit · redis_client
    plugins/        process_ai.py · archive.py · download.py · registry.py · discovery.py
    adapters/source/  base(Protocol) · mock · douyin_archive · official_export
    models.py       Tenant · User · Task · 各种 Schema
  fastapi_async_lib/   通用异步引擎（零业务依赖）
    engine/         queue_manager · redis_queue_manager · worker · worker_pool
                    state_machine · retry_policy · lease_registry · task_adapter
  alembic/          迁移
  scripts/          seed_demo.py · bench_stress.py · …
  tests/            66 条
frontend/src/       api/ · components/ · App.tsx
observability/      prometheus.yml · grafana provisioning + dashboard
docker-compose.yml         dev（bind 挂载）
docker-compose.prod.yml    生产叠加（!reset / !override）
deploy.sh                  一条命令：migrate → up -d
```

## 4. 关键取舍

| # | 决定 | 放弃了什么 / 代价 |
| :-- | :-- | :-- |
| 1 | **引擎与业务分开**：`fastapi_async_lib` 不知道 Task；靠 `TaskAdapter` / `PLUGIN` 注册接入 | 多一层间接；加新类型 = 写插件 + 注册 |
| 2 | **队列用 Redis list**（`queue:tasks` + `queue:processing`，`BLMOVE`） | 跨进程、重启不丢；但语义是 **at-least-once** |
| 3 | **lease + heartbeat + reclaim** | 崩溃后最多等 `LEASE_SECONDS`（8s）回收 → 精确一次要靠幂等 |
| 4 | **状态机** 管合法迁移（pending→running→done/failed/cancelled） | 不会出现“done 又变 running”的脏写；多一层 TransitionError 处理 |
| 5 | **`Idempotency-Key`** + 唯一部分索引 | 客户端重发不会重复建任务；同 key 不同 payload → 409 |
| 6 | **DB 是真相，SSE 只是通知** | 断线重连先拉快照；SSE 丢了也不影响正确性（1s 采样 → 短任务可能 0→100） |
| 7 | **JWT + RBAC + RLS 三道墙** + `token_version` 让旧 token 立刻失效 | 每次请求多查一次 user；改角色 / 改密码要 bump |
| 8 | **观测**：JSON 日志 + Counter / Gauge；**指标回调注入**（库不 import app）；backend `/metrics` + worker `:9101` 两个端点 | 指标 registry 是进程内的 → Prometheus 抓两个 |
| 9 | **迁移**：`deploy.sh` 先 `alembic upgrade head` → 再 `up -d`；只做 **expand→contract** | 不放应用启动（backend/worker 双抢）；生产不 `downgrade` |
| 10 | **限流**：Redis token bucket / 租户；队列长度保护 | 单租户默认 1/s burst 10 → 这是配置上限，不是容量；容量瓶颈在 worker（实测 ~18 个/s） |

## 5. 数据模型（要点）

| 表 | 关键列 |
| :-- | :-- |
| `tenant` | id · name |
| `users` | email · password_hash（bcrypt）· tenant_id · role(admin/member) · **token_version** |
| `task` | id · tenant_id · type · params(JSONB) · **status** · progress · message · result_path · attempt · next_retry_at · enqueued_at · idempotency_key |
| 索引 | `(tenant_id, idempotency_key)` unique（部分）· running 的 lease 索引 · `(status, created_at)` · retry 索引 |
| 约束 | `ck_status_valid` · `ck_user_role_valid` |

## 6. 边界（没做 / 已知）

- 镜像不推 registry、无 CD；回滚靠本地旧 image tag（`IMAGE_TAG=<旧 sha>`）。
- 单机 compose：无多副本；多副本需要 migrate job + 锁。
- at-least-once（没有 exactly-once）；靠幂等与覆盖写兜。
- 无日志聚合 / 无告警 / 无 HTTP 延迟 histogram。
- SSE 1s 采样：极短任务只看到 0→100。
- 前端没有注册页：演示账号靠 `scripts/seed_demo.py`。

## 7. 怎么加一种任务类型（不改引擎）

1. `app/plugins/<name>.py`：写 `async def run_xxx(task, db)`，末尾 `PLUGIN = {"name": "<type>", "runner": run_xxx}`。
2. 启动时 `discover_plugins()` 自动发现 → 注册到 registry。
3. 前端 `TaskForm` 加该类型（+ 它需要的参数）。
4. 补测试（状态机 / 类型校验），跑 `uv run pytest -q`。

旧版这份文档里关于 async worker 的细节（`Worker` / `WorkerPool` / `StateMachine`）仍在
`backend/fastapi_async_lib/engine/` 可读；本文只讲现在的系统。
