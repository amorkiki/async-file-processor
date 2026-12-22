import jwt, uuid
from datetime import datetime, timedelta, timezone
from app.core.config import JWT_SECRET, JWT_ALGORITHM


async def test_login_wrong_password(client):
    email = f"{uuid.uuid4().hex}@test.com"
    r = await client.post(
        "/auth/register",
        json={"email": email, "password": "Passw0rd!", "tenant_id": "t-test"},
    )
    assert r.status_code == 201

    r2 = await client.post(
        "/auth/login",
        json={"email": email, "password": "WrongPass1!"},
    )
    assert r2.status_code == 401
    assert r2.json()["code"] == "bad_credentials"


async def test_login_fake_email(client):
    email = f"{uuid.uuid4().hex}@test.com"
    r = await client.post(
        "/auth/login",
        json={"email": email, "password": "Passw0rd!"},
    )
    assert r.status_code == 401
    assert r.json()["code"] == "bad_credentials"


async def test_login_success(client):
    email = f"{uuid.uuid4().hex}@test.com"
    r = await client.post(
        "/auth/register",
        json={"email": email, "password": "Passw0rd!", "tenant_id": "t-test"},
    )
    assert r.status_code == 201

    r2 = await client.post(
        "/auth/login",
        json={"email": email, "password": "Passw0rd!"},
    )
    assert r2.status_code == 200
    assert r2.json()["access_token"] != ""


async def test_get_without_token(client):
    r = await client.get(f"/tasks/")
    assert r.status_code == 401
    assert r.json()["code"] == "unauthenticated"


async def test_get_with_expired_token(client):
    r = await client.get(
        f"/tasks/", headers={"Authorization": f"Bearer {_expired_token()}"}
    )
    assert r.status_code == 401
    assert r.json()["code"] == "token_expired"


async def test_get_with_wrong_token(client):
    r = await client.get(f"/tasks/", headers={"Authorization": f"Bearer xxxsss"})
    assert r.status_code == 401
    assert r.json()["code"] == "unauthenticated"


async def test_member_forbidden(client):
    from app.core.config import JWT_SECRET, JWT_ALGORITHM

    email = f"{uuid.uuid4().hex}@test.com"
    r1 = await client.post(
        "/auth/register",
        json={"email": email, "password": "Passw0rd!", "tenant_id": "t-test"},
    )
    assert r1.status_code == 201

    r2 = await client.post(
        "/auth/login", json={"email": email, "password": "Passw0rd!"}
    )
    token = r2.json()["access_token"]

    r3 = await client.get("/admin/tasks", headers={"Authorization": f"Bearer {token}"})
    assert r3.status_code == 403
    assert r3.json()["code"] == "forbidden"


async def test_me_fail_open_when_redis_down(client, monkeypatch):
    class _BrokenRedis:
        async def get(self, *a, **k):
            raise ConnectionError("redis down")

        async def set(self, *a, **k):
            raise ConnectionError("redis down")

    email = f"{uuid.uuid4().hex}@test.com"
    await client.post(
        "/auth/register",
        json={"email": email, "password": "Passw0rd!", "tenant_id": "t-test"},
    )
    token = (
        await client.post("/auth/login", json={"email": email, "password": "Passw0rd!"})
    ).json()["access_token"]
    monkeypatch.setattr("app.routers.auth.get_redis", lambda: _BrokenRedis())

    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["tenant_id"] == "t-test"


def _expired_token():
    return jwt.encode(
        {
            "sub": "u",
            "tenant_id": "t-test",
            "role": "admin",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )
