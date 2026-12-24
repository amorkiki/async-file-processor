from app.core.progress_bus import register, unregister, _fanout


def test_fanout_to_all_tenant_queues():
    q1 = register("t-test")
    q2 = register("t-test")
    q3 = register("t-test2")

    try:
        _fanout("t-test", {"task_id": "x", "status": "running"})

        assert q1.get_nowait() == {"task_id": "x", "status": "running"}
        assert q2.get_nowait() == {"task_id": "x", "status": "running"}  # 同租户各一份
        assert q3.empty()  # 别的租户没收到
    finally:
        unregister("t-test", q1)
        unregister("t-test", q2)
        unregister("t-test2", q3)


def test_unregister_stops_delivery():
    q = register("t-test")
    unregister("t-test", q)
    _fanout("t-test", {"task_id": "y"})
    assert q.empty()
