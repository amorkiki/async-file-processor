import jwt
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.models import CurrentUser
from app.core.config import JWT_SECRET, JWT_ALGORITHM
from app.core.db import get_session

bear = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bear),
    db: Session = Depends(get_session),
) -> CurrentUser:
    if credentials is None:
        raise HTTPException(401, "未认证", headers={"WWW-Authenticate": "Bearer"})

    try:
        payload = jwt.decode(
            credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "token 已过期", headers={"WWW-Authenticate": "Bearer"})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "token 无效", headers={"WWW-Authenticate": "Bearer"})

    db.info["tenant_id"] = payload["tenant_id"]

    return CurrentUser(
        sub=payload["sub"], tenant_id=payload["tenant_id"], role=payload["role"]
    )


def require_role(required: str):
    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role != required:
            raise HTTPException(status_code=403, detail="需要管理员权限")
        return user

    return checker
