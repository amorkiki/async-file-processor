import pytest

PAYLOAD = {"type": "download", "params": {"url": "http://example.com/a.zip"}}


async def test_same_key_same_payload_returns_same_task(client, auth_headers):
    h = {**auth_headers, "Idempotency-Key": "idem-1"}
    r1 = await client.post("/tasks/", json=PAYLOAD, headers=h)
    r2 = await client.post("/tasks/", json=PAYLOAD, headers=h)
    assert r1.status_code == 202 and r2.status_code == 202
    assert r1.json()["task_id"] == r2.json()["task_id"]
    lst = await client.get("/tasks/", headers=auth_headers)
    assert lst.json()["total"] == 1


async def test_same_key_different_payload_conflicts(client, auth_headers):
    PAYLOAD_2 = {"type": "download", "params": {"url": "http://example.com/b.zip"}}
    h = {**auth_headers, "Idempotency-Key": "idem-2"}
    r1 = await client.post("/tasks/", json=PAYLOAD, headers=h)
    assert r1.status_code == 202

    r2 = await client.post("/tasks/", json=PAYLOAD_2, headers=h)
    assert r2.status_code == 409
    assert r2.json()["code"] == "idempotency_conflict"


async def test_race_hits_23505_and_returns_same_task(client, auth_headers, monkeypatch):
    h = {**auth_headers, "Idempotency-Key": "idem-race"}
    r1 = await client.post("/tasks/", json=PAYLOAD, headers=h)
    assert r1.status_code == 202

    async def _miss(*a, **k):  # 假装快路径没看见（并发窗口）测的是并发双投的情况
        return None

    monkeypatch.setattr("app.routers.tasks.check_idem_key", _miss)

    r2 = await client.post("/tasks/", json=PAYLOAD, headers=h)
    assert r2.status_code == 202
    assert r2.json()["task_id"] == r1.json()["task_id"]
