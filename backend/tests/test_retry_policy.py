import pytest
from types import SimpleNamespace
from app.core.retry import RetryPolicy
from app.core.config import RETRY_BASE_SECONDS, RETRY_MAX_DELAY


def test_is_retriable_exception_types():
    p = RetryPolicy()
    assert p.is_retriable(TimeoutError())
    assert p.is_retriable(ConnectionError())
    assert not p.is_retriable(ValueError("boom"))


def test_is_retriable_sqlstate():
    p = RetryPolicy()
    e = Exception("deadlock")
    e.orig = SimpleNamespace(sqlstate="40P01")  # 类 40 → retry
    assert p.is_retriable(e)

    e2 = Exception("unique")
    e2.orig = SimpleNamespace(sqlstate="23505")  # 类 23 → bad_value → 不可重试
    assert not p.is_retriable(e2)


def test_backoff_grows_and_caps(monkeypatch):
    monkeypatch.setattr("app.core.retry.random.uniform", lambda a, b: 1.0)
    p = RetryPolicy()
    ds = [p.backoff_delay(i) for i in range(1, 7)]
    assert ds[0] == RETRY_BASE_SECONDS
    assert ds[1] == ds[0] * 2
    assert ds[-1] == RETRY_MAX_DELAY  # 封顶
    assert ds == sorted(ds)  # 单调不降
