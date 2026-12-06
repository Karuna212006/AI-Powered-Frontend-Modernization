"""Lightweight concurrent API smoke and latency benchmark script."""

import argparse
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import httpx


def _hit(client: httpx.Client, path: str) -> tuple[int, float]:
    start = time.perf_counter()
    resp = client.get(path)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return resp.status_code, elapsed_ms


def main() -> None:
    parser = argparse.ArgumentParser(description="EFTP API concurrent load smoke check")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Target API base URL")
    parser.add_argument("--requests", type=int, default=50, help="Total requests across /health and /metrics")
    parser.add_argument("--concurrency", type=int, default=8, help="Worker thread count")
    args = parser.parse_args()

    latencies: list[float] = []
    errors = 0
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=10.0) as client:
        paths = ["/health" if i % 2 == 0 else "/metrics" for i in range(args.requests)]
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            for code, ms in pool.map(lambda p: _hit(client, p), paths):
                latencies.append(ms)
                if code >= 400:
                    errors += 1

    latencies.sort()
    p95_idx = min(len(latencies) - 1, int(len(latencies) * 0.95))
    print(f"requests={len(latencies)} errors={errors} avg_ms={statistics.mean(latencies):.2f} p95_ms={latencies[p95_idx]:.2f}")


if __name__ == "__main__":
    main()
