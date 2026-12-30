"""建演示租户 + 演示账号（幂等）。

用法（仓库根）：
    docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backend \
        python scripts/seed_demo.py
"""

import bcrypt
from sqlmodel import select

from app.core.db import AdminSessionLocal
from app.models import Tenant, User

TENANT_ID = "t-demo"
EMAIL = "demo@example.com"
PASSWORD = "Passw0rd!"


def main() -> None:
    with AdminSessionLocal() as db:
        if db.get(Tenant, TENANT_ID) is None:
            db.add(Tenant(id=TENANT_ID, name="Demo"))
        if db.execute(select(User).where(User.email == EMAIL)).scalars().first() is None:
            db.add(
                User(
                    email=EMAIL,
                    password_hash=bcrypt.hashpw(
                        PASSWORD.encode(), bcrypt.gensalt()
                    ).decode(),
                    tenant_id=TENANT_ID,
                    role="member",
                )
            )
        db.commit()
    print(f"demo account: {EMAIL} / {PASSWORD} (tenant={TENANT_ID})")


if __name__ == "__main__":
    main()
