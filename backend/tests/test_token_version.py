import uuid
import jwt
from datetime import datetime, timezone, timedelta
from app.core.config import JWT_ALGORITHM, JWT_SECRET

PASSWORD = "Passw0rd!"


async def _new_user(client):
    email = f"{uuid.uuid4().hex}@test.com"
    r = await client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD, "tenant_id": "t-test"},
    )
    assert r.status_code == 201
    uid = r.json()["id"]

    r2 = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r2.status_code == 200

    return {"id": uid, "email": email, "token": r2.json()["access_token"]}


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _mint(sub: str, *, role: str = "member", ver: int | None = None) -> str:
    claims = {
        "sub": sub,
        "tenant_id": "t-test",
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    if ver is not None:
        claims["ver"] = ver
    return jwt.encode(claims, JWT_SECRET, algorithm=JWT_ALGORITHM)


async def test_login_token_has_ver_zero(client):
    u = await _new_user(client)
    payload = jwt.decode(u["token"], JWT_SECRET, algorithms=[JWT_ALGORITHM])
    assert payload["ver"] == 0


async def test_role_change_revokes_old_token(client, auth_headers):
    u = await _new_user(client)  # member
    r = await client.patch(
        f"/admin/users/{u['id']}/role",
        json={"role": "admin"},
        headers=auth_headers,  # ← test-admin（role=admin）的 token
    )
    assert r.status_code == 200

    r = await client.get("/admin/tasks", headers=_bearer(u["token"]))  # 旧 token
    assert r.status_code == 401
    assert r.json()["code"] == "unauthenticated"

    r = await client.post(
        "/auth/login", json={"email": u["email"], "password": PASSWORD}
    )
    new_token = r.json()["access_token"]
    payload = jwt.decode(new_token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    assert payload["ver"] == 1
    assert payload["role"] == "admin"
    r = await client.get("/admin/tasks", headers=_bearer(new_token))
    assert r.status_code == 200


async def test_missing_ver_is_treated_as_zero(client):
    u = await _new_user(client)
    token = _mint(u["id"])  # 无 ver claim → 按 0
    r = await client.get("/auth/me", headers=_bearer(token))
    assert r.status_code == 200


async def test_change_password_revokes_old_token(client):
    u = await _new_user(client)
    new_pw = "NewPassw0rd!"
    r = await client.post(
        "/auth/change-password",
        json={"old_password": PASSWORD, "new_password": new_pw},
        headers=_bearer(u["token"]),
    )
    assert r.status_code == 200
    r = await client.get("/auth/me", headers=_bearer(u["token"]))
    assert r.status_code == 401
    assert r.json()["code"] == "unauthenticated"
    r = await client.post("/auth/login", json={"email": u["email"], "password": new_pw})
    assert r.status_code == 200


async def test_deleted_user_token_rejected(client, auth_headers):
    u = await _new_user(client)
    r = await client.delete(f"/admin/users/{u['id']}", headers=auth_headers)
    assert r.status_code == 204
    r = await client.get("/auth/me", headers=_bearer(u["token"]))
    assert r.status_code == 401
