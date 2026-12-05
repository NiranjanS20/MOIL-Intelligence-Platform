"""
Measure time-to-data on mine selection:
1. Cold network fetch (parallel requests as fired on mine select)
2. Server warm re-fetch (subsequent network requests against in-memory server cache)
3. Client-side cached revisit (in-memory L1 cache simulation matching apiClient.ts)
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

import asyncio
import time
import httpx
from app.core.security import generate_demo_token

BASE_URL = "http://127.0.0.1:8008/api/v1"

async def fetch_mine_data(client, token: str, mine_id: str, is_admin: bool = True):
    headers = {"Authorization": f"Bearer {token}"}
    urls = [
        f"{BASE_URL}/mines/{mine_id}/workspace",
        f"{BASE_URL}/mines/{mine_id}/forecasting",
        f"{BASE_URL}/mines/{mine_id}/shortfall",
        f"{BASE_URL}/mines/{mine_id}/corrective-action",
    ]
    if is_admin:
        urls.append(f"{BASE_URL}/mines/{mine_id}/cause-analysis")

    t0 = time.perf_counter()
    tasks = [client.get(u, headers=headers) for u in urls]
    responses = await asyncio.gather(*tasks)
    t1 = time.perf_counter()

    for r in responses:
        assert r.status_code == 200, f"Error {r.status_code}: {r.text}"
        _ = r.json()  # parse JSON

    total_time_ms = (t1 - t0) * 1000
    return total_time_ms, len(responses)

async def simulate_client_cache_revisit(cached_data: dict, mine_id: str, is_admin: bool = True):
    urls = [
        f"/mines/{mine_id}/workspace",
        f"/mines/{mine_id}/forecasting",
        f"/mines/{mine_id}/shortfall",
        f"/mines/{mine_id}/corrective-action",
    ]
    if is_admin:
        urls.append(f"/mines/{mine_id}/cause-analysis")

    t0 = time.perf_counter()
    results = []
    for u in urls:
        # Match client cache key and retrieve in-memory object
        data = cached_data.get(u)
        results.append(data)
    t1 = time.perf_counter()
    return (t1 - t0) * 1000, len(results)

async def main():
    print("=" * 70)
    print("TIME-TO-DATA ON MINE SELECT: COLD VS REVISIT BENCHMARK")
    print("=" * 70)

    # Fetch token from server login to match secret
    async with httpx.AsyncClient(timeout=10.0) as client:
        login_res = await client.post("http://127.0.0.1:8008/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
        assert login_res.status_code == 200, f"Login failed: {login_res.text}"
        admin_token = login_res.json()["token"]
        mine_id = "dongri-buzurg"

        # 1. Cold mine select (first visit over HTTP)
        cold_time, count = await fetch_mine_data(client, admin_token, mine_id)
        print(f"1. Cold Mine Select (5 parallel endpoints over HTTP): {cold_time:.2f} ms")

        # 2. Server warm re-fetch (subsequent HTTP fetch, backend in-memory cache)
        server_revisits = []
        for _ in range(50):
            t, _ = await fetch_mine_data(client, admin_token, mine_id)
            server_revisits.append(t)
        avg_server_revisit = sum(server_revisits) / len(server_revisits)
        p50_server_revisit = sorted(server_revisits)[len(server_revisits)//2]
        p95_server_revisit = sorted(server_revisits)[int(len(server_revisits)*0.95)]
        print(f"2. Server Warm Revisit (5 parallel over HTTP, N=50):")
        print(f"   Mean: {avg_server_revisit:.2f} ms | p50: {p50_server_revisit:.2f} ms | p95: {p95_server_revisit:.2f} ms")

        # Prepare client-side cache objects
        headers = {"Authorization": f"Bearer {admin_token}"}
        cached_store = {}
        for ep in ["workspace", "forecasting", "shortfall", "corrective-action", "cause-analysis"]:
            resp = await client.get(f"{BASE_URL}/mines/{mine_id}/{ep}", headers=headers)
            cached_store[f"/mines/{mine_id}/{ep}"] = resp.json()["data"]

        # 3. Client-side cached revisit (Task 1.4 L1 client cache)
        client_revisits = []
        for _ in range(500):
            t, _ = await simulate_client_cache_revisit(cached_store, mine_id)
            client_revisits.append(t)
        avg_client_revisit = sum(client_revisits) / len(client_revisits)
        p50_client_revisit = sorted(client_revisits)[len(client_revisits)//2]
        p95_client_revisit = sorted(client_revisits)[int(len(client_revisits)*0.95)]
        print(f"3. Client L1 In-Memory Revisit (Instant UI render, N=500):")
        print(f"   Mean: {avg_client_revisit:.4f} ms | p50: {p50_client_revisit:.4f} ms | p95: {p95_client_revisit:.4f} ms")
        print("=" * 70)

if __name__ == "__main__":
    asyncio.run(main())
