from app.core.config import QUEUE_MAX_LENGTH


async def test_rate_limited(client, auth_headers, monkeypatch):

    async def _deny(tenant_id):
        return False

    monkeypatch.setattr("app.routers.tasks.allow", _deny)  # 假装令牌桶已空
    r = await client.post(
        "/tasks/", json={"type": "download", "params": {}}, headers=auth_headers
    )
    assert r.status_code == 429
    assert r.json()["code"] == "rate_limited"


async def test_queue_full(client, auth_headers, monkeypatch):

    async def _ok(tenant_id):
        return True

    monkeypatch.setattr("app.routers.tasks.allow", _ok)  # 别让限流先拦

    class _Full:
        async def length(self):
            return QUEUE_MAX_LENGTH

    monkeypatch.setattr("app.routers.tasks.get_queue_manager", lambda: _Full())
    r = await client.post(
        "/tasks/", json={"type": "download", "params": {}}, headers=auth_headers
    )
    assert r.status_code == 429
    assert r.json()["code"] == "queue_full"


async def test_queue_unknown(client, auth_headers, monkeypatch):

    async def _ok(tenant_id):
        return True

    monkeypatch.setattr("app.routers.tasks.allow", _ok)

    class _Broken:
        async def length(self):
            raise RuntimeError("redis down")

    monkeypatch.setattr("app.routers.tasks.get_queue_manager", lambda: _Broken())
    r = await client.post(
        "/tasks/", json={"type": "download", "params": {}}, headers=auth_headers
    )
    assert r.status_code == 503
    assert r.json()["code"] == "queue_unknown"
