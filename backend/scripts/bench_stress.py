#!/usr/bin/env python3
"""提交端压测（M10 重写版 · 只用标准库）。

走真实入口（nginx 的 /api），带 JWT。量的是「提交请求」的状态码与延迟
（不是任务执行时间）。

用法（仓库根）：
    python3 backend/scripts/bench_stress.py --n 30 --c 30
    python3 backend/scripts/bench_stress.py --n 200 --c 50

默认：base=http://localhost:8080/api（或 BENCH_BASE / --base）
      email=demo@example.com / Passw0rd!
      type=archive params={"source":"mock"}

注意：
    - 默认限流 1/s burst 10 → n > 10 会看到 429 rate_limited（设计如此）
    - 429 queue_full → 背压（QUEUE_MAX_LENGTH）
    - 只测提交；要看任务吞吐看 Grafana（task_finished_total）
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def _request(url, body=None, token=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"content-type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url, data=data, headers=headers, method="POST" if data is not None else "GET"
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, time.perf_counter() - t0, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, time.perf_counter() - t0, exc.read()


def login(base, email, password):
    st, _, raw = _request(
        f"{base}/auth/login", body={"email": email, "password": password}
    )
    if st != 200:
        raise SystemExit(f"login failed: HTTP {st} {raw[:200]!r}")
    return json.loads(raw)["access_token"]


def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    idx = min(int(round((p / 100.0) * (len(sorted_vals) - 1))), len(sorted_vals) - 1)
    return sorted_vals[idx]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("BENCH_BASE", "http://localhost:8080/api"))
    ap.add_argument("--email", default="demo@example.com")
    ap.add_argument("--password", default="Passw0rd!")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--c", type=int, default=10)
    ap.add_argument("--type", default="archive")
    ap.add_argument("--params", default='{"source":"mock"}')
    args = ap.parse_args()
    base = args.base.rstrip("/")
    body = {"type": args.type, "params": json.loads(args.params)}

    token = login(base, args.email, args.password)

    def one(_):
        return _request(f"{base}/tasks/", body=body, token=token)

    counts = {}
    lat = []
    first_err_body = None
    with ThreadPoolExecutor(max_workers=args.c) as ex:
        for st, elapsed, raw in ex.map(one, range(args.n)):
            counts[st] = counts.get(st, 0) + 1
            if 200 <= st < 300:
                lat.append(elapsed * 1000.0)
            elif first_err_body is None:
                first_err_body = raw[:200]

    lat.sort()
    print(f"n={args.n} c={args.c} type={args.type} base={base}")
    for st in sorted(counts):
        print(f"  HTTP {st}: {counts[st]}")
    if lat:
        print(
            "  2xx latency ms: "
            f"mean={sum(lat)/len(lat):.1f} "
            f"p50={percentile(lat, 50):.1f} p95={percentile(lat, 95):.1f} "
            f"max={lat[-1]:.1f}"
        )
    if first_err_body is not None:
        print(f"  first non-2xx body: {first_err_body!r}")
    print("  429 rate_limited = 限流（RATE_LIMIT_*）; 429 queue_full = 背压（QUEUE_MAX_LENGTH）")


if __name__ == "__main__":
    main()
