import asyncio
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from contextlib import asynccontextmanager
from app.routers import tasks, auth, admin
from app.models import ErrorOut
from app.core.engine import start_engine, stop_engine, get_queue_manager
from app.plugins.discovery import discover_plugins
from app.core.config import WORKER_COUNT, QUEUE_BACKEND
from app.core.sqlstate import sqlstate_of, disposition, message_for
from app.core.progress_bus import poll_loop
from app.core.errors import AppError, ErrorCode
from app.core.db import AdminSessionLocal
from app.core.lease import unenqueued_loop
from app.core.logging_config import setup_logging

setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. 建表已交给 Alembic：alembic upgrade head

    # 2. 注册业务执行器
    discover_plugins()
    print("✅ 执行器注册完成")

    # 3. 启动引擎
    if QUEUE_BACKEND == "memory":
        await start_engine(worker_count=WORKER_COUNT)

    # 4. 轮询活跃任务集和未入队任务集
    bus_task = asyncio.create_task(poll_loop())
    enq_task = asyncio.create_task(
        unenqueued_loop(AdminSessionLocal, get_queue_manager())
    )

    yield

    bus_task.cancel()
    enq_task.cancel()

    # 5. 关闭时停止引擎
    if QUEUE_BACKEND == "memory":
        await stop_engine()


app = FastAPI(
    title="异步文件处理服务",
    description="...",
    version="0.1.0",
    lifespan=lifespan,
)

# ------------------- 配置 CORS -------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------- 挂载路由 -------------------
app.include_router(tasks.router)
app.include_router(auth.router)
app.include_router(admin.router)


# ------------------- 根路径 -------------------
@app.get("/")
async def root():
    return {"message": "Async File Processor API"}


# ------------------- 健康检查 -------------------
@app.get("/health")
async def health():
    return {"status": "ok"}


# ------------------- 指标模块 -------------------
@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ------------------- 全局异常处理 -------------------
_STATUS_TO_CODE = {
    400: ErrorCode.VALIDATION_FAILED,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    409: ErrorCode.CONFLICT,
    422: ErrorCode.VALIDATION_FAILED,
    429: ErrorCode.RATE_LIMITED,
    503: ErrorCode.QUEUE_UNKNOWN,
}


def error_response(
    status_code: int,
    code: ErrorCode,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ErrorOut(code=code, message=message).model_dump(mode="json"),
        headers=headers,
    )


@app.exception_handler(AppError)
async def app_err_handler(request: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message, exc.headers)


@app.exception_handler(HTTPException)
async def http_exc_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = _STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
    return error_response(exc.status_code, code, str(exc.detail), headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return error_response(422, ErrorCode.VALIDATION_FAILED, "请求参数校验失败")


@app.exception_handler(SQLAlchemyError)
async def db_err_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """所有数据库异常的唯一入口 —— 按 SQLSTATE 分派，不匹配文本。

    ⚠️ 不再注册 IntegrityError / DataError 等子类，会遮蔽这里
    """

    state = sqlstate_of(exc)
    raw = str(getattr(exc, "orig", exc))

    if state is None:
        # 没到数据库：PendingRollbackError 这类客户端会话错误
        return error_response(
            500,
            ErrorCode.INTERNAL_ERROR,
            "服务器内部错误（数据库不可用或会话状态异常）",
        )

    if disposition(state) == "bad_value":
        return error_response(400, ErrorCode.INVALID_VALUE, message_for(state, raw))
    if disposition(state) == "must_rollback":
        return error_response(409, ErrorCode.CONFLICT, message_for(state, raw))
    # 40001 / 40P01 现在没有可达路径，先留着位置
    return error_response(500, ErrorCode.INTERNAL_ERROR, "数据库错误")


@app.exception_handler(Exception)
async def generic_handler(request: Request, exc: Exception) -> JSONResponse:
    # ⚠️ 生产环境这里要先 logger.exception(exc) 记录堆栈，再返回 500
    print(f"⚠️ 未捕获异常: {exc}")  # 临时打印，方便调试
    return error_response(500, ErrorCode.INTERNAL_ERROR, "服务器内部错误")
