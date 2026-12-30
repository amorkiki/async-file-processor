# Async File Processor

异步文件处理平台：提交任务 → SSE 实时进度 → 完成下载 → 看板可观测。

## 这是什么

- 三种任务：**Process**（文档清洗 / 分块 → JSON）· **Archive**（收藏归档导出 → md / csv）· **Download**
- **SSE 实时进度** `/tasks/events`（断线可重连）
- 完成后**下载结果** `/tasks/{id}/result`
- **Prometheus + Grafana**：任务吞吐 / 积压

## 架构（四层）

| 层 | 技术 |
| :-- | :--- |
| 前端 | React + Vite · nginx（`/api` 反代到 backend） |
| API | FastAPI · JWT · RBAC · 行级隔离（RLS） |
| Worker | 独立进程 · Redis 队列 · lease / 重试 |
| 数据 | PostgreSQL（Alembic 迁移）· Redis |
| 观测 | Prometheus · Grafana |

详见 [ARCHITECTURE.md](./ARCHITECTURE.md)。

## 快速开始

前置：Docker Desktop（含 docker compose）。

```bash
git clone https://github.com/amorkiki/async-file-processor.git
cd async-file-processor
./deploy.sh          # 迁移 + 起 7 个服务（会先 build 镜像）
```

首次需要一个演示账号（全新的库没有用户、前端没有注册页）：

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backend \
    python scripts/seed_demo.py
# → demo account: demo@example.com / Passw0rd!
```

打开 **http://localhost:8080** 登录 `demo@example.com` / `Passw0rd!`。
其它入口：Grafana http://localhost:3001（`admin` / `admin`）· Prometheus http://localhost:9090。

> **改了代码之后**：`docker compose -f docker-compose.yml -f docker-compose.prod.yml build backend worker frontend` → `./deploy.sh`（prod 跑的是镜像里的代码，不 rebuild 还是旧的）。

## 走一遍（5 步）

1. 登录 `demo@example.com` / `Passw0rd!`
2. 新建任务 → **Process** → 上传一个 `.txt`（自己造一个也行：`printf '  你好 世界  \n\n 异步文件处理 \n' > demo.txt`）→ 提交
3. 看「实时进度」——不用刷新，SSE 推着走；完成 → **下载结果**（JSON：total_chars / chunk_count / chunks）
4. **Archive** → source=`mock` → 提交 → 下载 md；或 source=`douyin_export` 上传一份导出 JSON、`official_export` 上传一份 CSV —— 注意 accept 只允许对应后缀
5. Grafana `http://localhost:3001` → **Task throughput (done / s)** 面板

## 文档

- [ARCHITECTURE.md](./ARCHITECTURE.md) —— 四层 / 数据流 / 取舍
- [DEPLOY.md](./DEPLOY.md) —— 部署

## 测试

```bash
cd backend && uv run pytest -q     # 66 passed
cd frontend && npm test -- --run   # 26 passed
```

CI：`.github/workflows/ci.yml`（PR 触发：backend / frontend / build 三 job）。

## 技术栈

| 后端 | 前端 | 数据 | 运维 |
| :-- | :-- | :-- | :-- |
| FastAPI · SQLModel · Alembic | React · Vite · Vitest | PostgreSQL · Redis | Docker Compose · Prometheus · Grafana |

## 目录结构

```text
backend/          FastAPI 应用 + 通用异步引擎（fastapi_async_lib/）+ 测试
frontend/         React + Vite + nginx.conf（/api 反代）
observability/    prometheus.yml · Grafana provisioning / dashboard
deploy.sh         一条命令部署：migrate → up -d
docker-compose*.yml   dev / prod 叠加 / ci
```

## License

MIT
