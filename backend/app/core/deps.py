import jwt
from fastapi import Depends
from sqlalchemy.orm import Session
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.models import CurrentUser, User
from app.core.config import JWT_SECRET, JWT_ALGORITHM
from app.core.db import get_session
from app.core.errors import AppError, ErrorCode

bear = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bear),
    db: Session = Depends(get_session),
) -> CurrentUser:
    if credentials is None:
        raise AppError(
            status_code=401,
            code=ErrorCode.UNAUTHENTICATED,
            message="未认证",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError:
        raise AppError(
            status_code=401,
            code=ErrorCode.TOKEN_EXPIRED,
            message="token 已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise AppError(
            status_code=401,
            code=ErrorCode.UNAUTHENTICATED,
            message="token 无效",
            headers={"WWW-Authenticate": "Bearer"},
        )

    db.info["tenant_id"] = payload["tenant_id"]

    user = db.get(User, payload["sub"])
    if user is None:
        raise AppError(
            status_code=401,
            code=ErrorCode.UNAUTHENTICATED,
            message="用户不存在",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if payload.get("ver", 0) != user.token_version:
        raise AppError(
            status_code=401,
            code=ErrorCode.UNAUTHENTICATED,
            message="登录已失效，请重新登录",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return CurrentUser(
        sub=payload["sub"], tenant_id=payload["tenant_id"], role=payload["role"]
    )


def require_role(required: str):
    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role != required:
            raise AppError(
                status_code=403, code=ErrorCode.FORBIDDEN, message="需要管理员权限"
            )
        return user

    return checker
