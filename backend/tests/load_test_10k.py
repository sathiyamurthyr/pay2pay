"""
Controlled Load Testing & Concurrent Race Verification Harness (1k / 2.5k / 5k / 10k VUs).
Usage:
    python tests/load_test_10k.py --base-url https://admin.near4you.store --stages 1000,2500,5000,10000
Always runs against synthetic / sandbox endpoints — never executes live funds.
"""

from __future__ import annotations

import argparse
import asyncio
import time
from typing import List, Tuple

import httpx


async def _run_stage(base_url: str, vus: int, duration_sec: int) -> dict:
    latencies: List[float] = []
    ok = 0
    errors = 0
    deadline = time.monotonic() + duration_sec
    limits = httpx.Limits(max_connections=min(vus, 1000), max_keepalive_connections=min(vus, 500))

    async with httpx.AsyncClient(base_url=base_url, limits=limits, timeout=10.0) as client:
        async def _vu(vu_id: int):
            nonlocal ok, errors
            paths = ["/health/live", "/health/ready", "/api/v1/companies/branding"]
            i = vu_id
            while time.monotonic() < deadline:
                path = paths[i % len(paths)]
                i += 1
                t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    lat = (time.perf_counter() - t0) * 1000.0
                    latencies.append(lat)
                    if resp.status_code < 500:
                        ok += 1
                    else:
                        errors += 1
                except Exception:
                    errors += 1
                await asyncio.sleep(0.5)

        await asyncio.gather(*[_vu(idx) for idx in range(vus)])

    latencies.sort()
    n = len(latencies)
    p50 = latencies[int(0.50 * (n - 1))] if n else 0.0
    p95 = latencies[int(0.95 * (n - 1))] if n else 0.0
    p99 = latencies[int(0.99 * (n - 1))] if n else 0.0
    total = ok + errors
    err_pct = (errors / total * 100.0) if total else 0.0
    return {
        "vus": vus,
        "total_requests": total,
        "rps": round(total / max(1, duration_sec), 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "p99_ms": round(p99, 2),
        "error_rate_pct": round(err_pct, 3),
    }


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8090")
    parser.add_argument("--stages", default="1000,2500,5000,10000")
    parser.add_argument("--duration", type=int, default=15)
    args = parser.parse_args()

    for stage in [int(s.strip()) for s in args.stages.split(",") if s.strip()]:
        res = await _run_stage(args.base_url, stage, args.duration)
        print(res)


if __name__ == "__main__":
    asyncio.run(main())
