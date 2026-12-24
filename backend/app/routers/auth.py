# auth.py
import bcrypt
import jwt
import json
import logging
from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select, update
from datetime import datetime, timezone, timedelta
from app.core.config import JWT_SECRET, JWT_ALGORITHM, JWT_EXPIRE_MINUTES, CACHE_TTL
from app.models import (
    Tenant,
    User,
    ErrorOut,
    RegisterIn,
    LoginIn,
    TokenOut,
    CurrentUser,
    ChangePwd,
)
from app.core.db import get_session
from app.core.security import validate_password_strength
from app.core.sqlstate import sqlstate_of
from app.core.deps import get_current_user
from app.core.redis_client import get_redis
from app.core.cache_keys import me_key
from app.core.errors import AppError, ErrorCode

DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt(rounds=12)).decode()

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    status_code=201,
    summary="注册",
    description="新用户输入email+password+tenant_id进行注册",
    responses={
        422: {"model": ErrorOut, "description": ""},
        409: {"model": ErrorOut, "description": "该邮箱已注册，请直接登录或找回密码"},
        404: {"model": ErrorOut, "description": "tenant_id 不存在"},
    },
)
async def register_in(payload: RegisterIn, db: Session = Depends(get_session)):
    msg = validate_password_strength(payload.password)
    if msg:
        raise AppError(status_code=422, code=ErrorCode.VALIDATION_FAILED, message=msg)

    if not db.get(Tenant, payload.tenant_id):
        raise AppError(
            status_code=404, code=ErrorCode.TENANT_NOT_FOUND, message="tenant_id 不存在"
        )

    exsisting = db.execute(select(User).where(User.email == payload.email)).first()
    if exsisting:
        raise AppError(
            status_code=409, code=ErrorCode.EMAIL_TAKEN, message="该邮箱已注册"
        )

    hash = bcrypt.hashpw(payload.password.encode(), bcrypt.gensalt(rounds=12)).decode()
    user = User(email=payload.email, password_hash=hash, tenant_id=payload.tenant_id)
    db.add(user)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        if sqlstate_of(e) == "23505":
            raise AppError(
                status_code=409, code=ErrorCode.EMAIL_TAKEN, message="该邮箱已注册"
            )
        raise
    db.refresh(user)
    return {"id": user.id}


@router.post(
    "/login",
    status_code=200,
    response_model=TokenOut,
    summary="登录",
    description="用户输入email+password登录",
    responses={
        401: {"model": ErrorOut, "description": "邮箱或密码错误"},
    },
)
async def login(payload: LoginIn, db: Session = Depends(get_session)) -> TokenOut:
    user = db.execute(select(User).where(User.email == payload.email)).scalars().first()
    if not user:
        bcrypt.checkpw(payload.password.encode(), DUMMY_HASH.encode())
        raise AppError(
            status_code=401, code=ErrorCode.BAD_CREDENTIALS, message="邮箱或密码错误"
        )
    if not bcrypt.checkpw(payload.password.encode(), user.password_hash.encode()):
        raise AppError(
            status_code=401, code=ErrorCode.BAD_CREDENTIALS, message="邮箱或密码错误"
        )
    payload_claims = {
        "sub": user.id,
        "tenant_id": user.tenant_id,
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRE_MINUTES),
        "ver": user.token_version,
    }
    token = jwt.encode(payload_claims, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return TokenOut(access_token=token)


@router.post(
    "/change-password",
    status_code=200,
    summary="修改密码",
    responses={400: {"model": ErrorOut, "description": "旧密码不正确"}},
)
async def change_pwd(
    payload: ChangePwd,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    row = db.get(User, user.sub)
    if row is None or not bcrypt.checkpw(
        payload.old_password.encode(), row.password_hash.encode()
    ):
        raise AppError(
            status_code=400, code=ErrorCode.OLD_PASSWORD_WRONG, message="旧密码不正确"
        )

    new_hash = bcrypt.hashpw(
        payload.new_password.encode(), bcrypt.gensalt(rounds=12)
    ).decode()

    db.execute(
        update(User)
        .where(User.id == row.id)
        .values(password_hash=new_hash, token_version=User.token_version + 1)
    )
    db.commit()


@router.get(
    "/me",
    status_code=200,
    response_model=CurrentUser,
    summary="我的",
    description="查看当前用户",
)
async def me(
    user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_session)
) -> CurrentUser:
    cached = await _get_cached_user(user.sub)
    if cached:
        return cached
    else:
        row = db.get(User, user.sub)
        if row is None:
            raise AppError(
                status_code=404, code=ErrorCode.USER_NOT_FOUND, message="用户不存在"
            )

        await _cache_user(row)
    return CurrentUser(sub=row.id, tenant_id=row.tenant_id, role=row.role)


async def _cache_user(user: User) -> None:
    try:
        await get_redis().set(
            me_key(user.id),
            json.dumps(
                {"sub": user.id, "tenant_id": user.tenant_id, "role": user.role}
            ),
            ex=CACHE_TTL,
        )
    except Exception as exc:
        logger.warning("缓存降级：写失败，忽略（%s）", exc)
        return None


async def _get_cached_user(user_id: str) -> dict | None:
    try:
        raw = await get_redis().get(me_key(user_id))
    except Exception as exc:
        logger.warning("缓存降级：读失败，直接查库（%s）", exc)
        return None
    return json.loads(raw) if raw else None
