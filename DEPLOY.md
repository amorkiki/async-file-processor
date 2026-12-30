# 部署与运维指南（DEPLOY / RUNBOOK）

> 面向“把系统跑起来并让它一直活着”的人。
> 架构看 [ARCHITECTURE.md](./ARCHITECTURE.md)，5 步旅程看 [README.md](./README.md)。

## 1. 拓扑与入口

`docker-compose.yml`（dev）+ `docker-compose.prod.yml`（**叠加**，`-f` 两次）→ **7 个服务**：

| 服务 | 说明 | 宿主端口 |
| :-- | :-- | :-- |
| frontend | nginx：静态 + `/api/` 反代到 `backend:8000` | **8080 → 80** |
| backend | FastAPI（`/metrics` 也有） | 无（只在网络内） |
| worker | `python -m app.worker_main`（另有 metrics `:9101`） | 无 |
| db | PostgreSQL 16 | 无 |
| redis | Redis 7 | 无 |
| prometheus | 抓 backend / worker 的 `/metrics` | 9090 |
| grafana | 看板（provisioning 自动加载） | 3001 → 3000 |

网络：`edge`（frontend ↔ backend）· `data`（backend/worker ↔ db/redis）—— frontend 到不了 db。
卷：`pgdata`（数据库）· `appdata`（`/app/data`：uploads / output）。
`prod` 叠加后 **整份 compose 都没有源码挂载**：跑的是**镜像里的代码**。

## 2. 首次部署

```zsh
git clone https://github.com/amorkiki/async-file-processor.git
cd async-file-processor
./deploy.sh
```

`./deploy.sh` 干两件事（`set -euo pipefail`，失败即停）：

1. `docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backend alembic upgrade head`
2. `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d`

**首次要建演示账号**（全新的库没有 tenant / user，前端没有注册页）：

```zsh
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backend python scripts/seed_demo.py
# → demo@example.com / Passw0rd! （tenant t-demo）
```

然后打开 http://localhost:8080 登录。

> **改了代码之后**：`docker compose -f docker-compose.yml -f docker-compose.prod.yml build backend worker frontend` → `./deploy.sh`。
> 不 build = 还是旧镜像（跑的还是旧代码）。

## 3. 日常命令

```zsh
# 省事：先在当前 shell 定义 comp（或每次写全）
comp() { docker compose -f docker-compose.yml -f docker-compose.prod.yml "$@"; }

comp ps                       # 状态（healthy？）
comp logs -f backend worker   # 日志（JSON）
comp restart backend          # 重启某服务
comp down                     # 停（卷还在）
comp down -v                  # ⚠️ 停 + 删卷 = 清库、清 uploads/output
```

**健康检查**：

```zsh
curl -s http://localhost:8080/api/health          # {"status":"ok"}
comp exec -T backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').status)"
```

**看板**：Grafana http://localhost:3001（`admin` / `admin`；匿名也能看）· Prometheus http://localhost:9090。
面板：**Task throughput (done / s)**（`sum(rate(task_finished_total{status="done"}[1m]))`）· **Pending tasks**。

**看指标**（backend 的 8000 不在宿主）：

```zsh
comp exec -T backend python -c "
import urllib.request
t=urllib.request.urlopen('http://127.0.0.1:8000/metrics').read().decode()
print('\n'.join(l for l in t.splitlines() if l.startswith(('tasks_pending','task_finished_total'))))"
```

## 4. 配置（环境变量）

- `.env`（本地、**gitignored**）从 `.env.example` 抄：**30 个变量**（必填 8 · 可选 16 · 构建 2）
- **必填缺了会 fail-fast**：compose `${VAR:?msg}` 直接报错；`config.py` 也有 RuntimeError（`JWT_SECRET ≥ 32`、`QUEUE_BACKEND=redis` 时 `REDIS_URL` 必填）
- 可选变量都有默认值（`_read_int_env`）：`WORKER_COUNT=3`、`RATE_LIMIT_RATE=1`、`RATE_LIMIT_BURST=10`、`QUEUE_MAX_LENGTH=1000`、`HEARTBEAT_SECONDS=3`、`LEASE_SECONDS=8`、`RETRY_MAX_ATTEMPTS=3` …
- **密钥不进 git / 镜像 / 日志**：别把 `docker compose config` 的明文贴出去
- 改 env 后：`comp up -d`（backend 等重建即可，不需要 build）

**限流**（per tenant token bucket）：`RATE_LIMIT_RATE`（默认 1/s）· `RATE_LIMIT_BURST`（默认 10）。
`RATE_LIMIT_*` 已经通过 `x-app-env` 从 `.env` 透传；临时放大压测后记得改回来。

## 5. 迁移

- **在 `deploy.sh` 的第 1 步**（一个一次性的 `run --rm backend alembic upgrade head`），成功了才 `up -d`。
- 手动：`comp run --rm backend alembic upgrade head` · 查：`comp run --rm backend alembic current` · 漂移：`comp run --rm backend alembic check`（应 `No new upgrade operations detected.`）
- **新增迁移**：改 `models.py` → `cd backend && uv run alembic revision -m "…"`（宿主机）→ 手写 `upgrade/downgrade` → **build 后才进镜像** → `./deploy.sh`
- **只做 expand → contract**：加 nullable 列 / 先加后删；不 rename、不突然 NOT NULL。回滚时 DB **不回滚**，旧代码要在新 schema 上能跑。

## 6. 回滚

```zsh
# 前提：旧 image tag 还在（发版前留一个）
docker tag async-file-processor-backend:latest  async-file-processor-backend:prev
docker tag async-file-processor-worker:latest   async-file-processor-worker:prev
docker tag async-file-processor-frontend:latest async-file-processor-frontend:prev

# 回滚：只换 image（不要再跑 deploy.sh 的 migrate —— 旧镜像认不得新 revision）
IMAGE_TAG=prev docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

- **代码回滚、数据库不回滚**（`alembic downgrade` 删列 = 数据没了）
- `latest` 被覆盖就没得回 → 回滚靠你留的旧 tag
- migrate 失败：`deploy.sh` 的 `set -euo pipefail` 会停住 → 新版本不会被起

## 7. 数据

| 卷 | 内容 |
| :-- | :-- |
| `async-file-processor_pgdata` | PostgreSQL 数据 |
| `async-file-processor_appdata` | `/app/data`（uploads / output） |

- `comp down` 保留卷；`comp down -v` **删卷**（`appdata`、`pgdata` 一起没）
- 清某个卷：`docker volume rm async-file-processor_appdata`
- 查看输出：`comp exec -T backend ls /app/data/output`

## 8. 观测（出问题先看这里）

- **日志**：JSON 一行一条（`ts` / `level` / `logger` / `msg`）→ `comp logs backend | tail`；`jq` 可按字段筛
- **指标**：`/metrics`（backend）· worker `:9101`；Prometheus targets 应 `backend up` · `worker up`
- **看板**：Grafana 的 Task throughput / Pending tasks
- 查 Prometheus：`curl -s 'localhost:9090/api/v1/query?query=tasks_pending'`

## 9. 常见故障

| 现象 | 原因 / 修 |
| :-- | :--- |
| 8080 登录失败 `ERR_CONNECTION_REFUSED` | 前端 BASE_URL 要 `/api`（同源）；nginx 要有 `location /api/` 反代 |
| 改了代码没生效 | **prod 跑镜像**：要 `comp build …` → `./deploy.sh` |
| `/health` 404 / 新接口 404 | 同上：镜像是旧的 |
| 上传 413 | nginx `client_max_body_size`（现在 20m） |
| healthcheck 用 `localhost` 连不上 | 用 `127.0.0.1`（nginx 只听 IPv4） |
| 命名卷新建时 `mkdir … file exists` | backend/worker 同时 copy-up 的竞态 → 重试 / 预建目录 |
| 80 端口被占 | 本机 Apache（httpd）→ prod 入口用 8080 |
| 迁移没跑 / current 旧 | build 之前跑了旧镜像的 alembic → `comp build` → `./deploy.sh` |
| 单租户 429 `rate_limited` | 正常：burst 10 → 之后 1/s；`RATE_LIMIT_*` 可配 |
| 429 `queue_full` | `QUEUE_MAX_LENGTH=1000` 背压 |
| 任务一直 pending | 看 worker 是否 running；`enqueued_at` NULL 有 `rescan_unenqueued`；`docker compose logs worker` |

## 10. dev 环境（改代码时用）

```zsh
docker compose up -d          # 只 base：有 ./backend:/app bind 挂载 → 改代码即时生效
```

- 端口：frontend 3000 · backend 8000 · db 5432 · redis 6379（dev compose 默认）
- **同一个 project name** —— dev ↔ prod 切换会重建容器、换网络/卷挂载。切回 prod：`./deploy.sh`
- 测试（宿主机 `.venv` 有 dev 依赖；需 export env —— 见 `.github/workflows/ci.yml`）

## 11. 测试 / CI

- `cd backend && uv run pytest -q` → **66 passed**；`uv run ruff check .`
- `cd frontend && npm test -- --run` → **26 passed**；`npx eslint .` · `npx tsc -b`
- CI：`.github/workflows/ci.yml`（PR：backend / frontend / build 三 job）
