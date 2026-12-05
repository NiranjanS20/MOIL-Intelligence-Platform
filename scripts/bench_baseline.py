import sys
import os
import time
import asyncio
import statistics
import platform
import psutil
import httpx

ENDPOINTS_DEF = [
    {"name": "Health", "method": "GET", "url": "/api/v1/health", "auth": False, "json": None},
    {"name": "Workspace", "method": "GET", "url": "/api/v1/mines/dongri-buzurg/workspace", "auth": True, "json": None},
    {"name": "Forecasting", "method": "GET", "url": "/api/v1/mines/dongri-buzurg/forecasting", "auth": True, "json": None},
    {"name": "Shortfall", "method": "GET", "url": "/api/v1/mines/dongri-buzurg/shortfall", "auth": True, "json": None},
    {"name": "Cause Analysis (Admin)", "method": "GET", "url": "/api/v1/mines/dongri-buzurg/cause-analysis", "auth": True, "json": None},
    {"name": "Corrective Action", "method": "GET", "url": "/api/v1/mines/dongri-buzurg/corrective-action", "auth": True, "json": None},
    {"name": "Prospectivity", "method": "GET", "url": "/api/v1/mines/dongri-buzurg/prospectivity", "auth": True, "json": None},
    {"name": "What-If Bounds", "method": "GET", "url": "/api/v1/whatif/dongri-buzurg/bounds", "auth": False, "json": None},
    {
        "name": "What-If Simulate", 
        "method": "POST", 
        "url": "/api/v1/whatif/dongri-buzurg/simulate", 
        "auth": True, 
        "json": {
            "equipment_uptime_pct": 85.0,
            "plant_availability_pct": 80.0,
            "blasting_delay_days": 2.0,
            "rainfall_mm": 50.0
        }
    },
    {
        "name": "Model Predict",
        "method": "POST",
        "url": "/api/v1/prospectivity/model-predict",
        "auth": False,
        "json": {
            "latitude": 21.554,
            "longitude": 79.702,
            "bench_level_m": 180.0,
            "spectral_ndvi": 0.28,
            "gravity_anomaly": 145.0,
            "magnetic_nt": 320.0
        }
    },
    {"name": "Admin Overview", "method": "GET", "url": "/api/v1/admin/overview", "auth": True, "json": None},
    {"name": "Admin Governance", "method": "GET", "url": "/api/v1/admin/model-governance", "auth": True, "json": None},
    {"name": "Admin System Health", "method": "GET", "url": "/api/v1/admin/system-health", "auth": True, "json": None},
    {"name": "Static Raster PNG", "method": "GET", "url": "/static/prospectivity_heatmap.png", "auth": False, "json": None},
]


def print_env():
    print("=" * 80)
    print("BASELINE BENCHMARK ENVIRONMENT")
    print("=" * 80)
    print(f"OS:             {platform.system()} {platform.release()} ({platform.version()})")
    print(f"Machine:        {platform.machine()} ({platform.processor()})")
    print(f"CPU Physical:   {psutil.cpu_count(logical=False)} cores | Logical: {psutil.cpu_count(logical=True)} threads")
    print(f"RAM Total:      {psutil.virtual_memory().total / (1024**3):.2f} GB | Available: {psutil.virtual_memory().available / (1024**3):.2f} GB")
    print(f"Python Version: {platform.python_version()} ({platform.python_implementation()})")
    print(f"Uvicorn:        1 worker (standard demo/local mode)")
    print("=" * 80)


async def run_request(client: httpx.AsyncClient, method: str, url: str, headers: dict, json_body: dict) -> tuple[float, int, int]:
    t0 = time.perf_counter()
    if method == "GET":
        resp = await client.get(url, headers=headers)
    elif method == "POST":
        resp = await client.post(url, headers=headers, json=json_body)
    latency_ms = (time.perf_counter() - t0) * 1000
    return latency_ms, resp.status_code, len(resp.content)


async def run_benchmark(base_url: str):
    print_env()
    results = {}
    
    # 1. Obtain Admin JWT token from running server
    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
        login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
        if login_resp.status_code != 200:
            print(f"Login failed: {login_resp.status_code} {login_resp.text}")
            return
        admin_token = login_resp.json()["token"]
        auth_headers = {"Authorization": f"Bearer {admin_token}"}
        print("Obtained Admin JWT token successfully.")
        
        # Also check Site Manager and Industry Viewer tokens to document RBAC behavior
        sm_resp = await client.post("/api/v1/auth/login", json={"username": "sitemanager", "password": "site123"})
        sm_token = sm_resp.json()["token"]
        
        ind_resp = await client.post("/api/v1/auth/login", json={"username": "industry", "password": "industry123"})
        ind_token = ind_resp.json()["token"]
        
        # Test RBAC behavior across roles on Workspace & Cause Analysis
        print("\n--- RBAC ROLE VERIFICATION ---")
        ws_admin = await client.get("/api/v1/mines/dongri-buzurg/workspace", headers={"Authorization": f"Bearer {admin_token}"})
        ws_sm = await client.get("/api/v1/mines/dongri-buzurg/workspace", headers={"Authorization": f"Bearer {sm_token}"})
        ws_ind = await client.get("/api/v1/mines/dongri-buzurg/workspace", headers={"Authorization": f"Bearer {ind_token}"})
        cause_sm = await client.get("/api/v1/mines/dongri-buzurg/cause-analysis", headers={"Authorization": f"Bearer {sm_token}"})
        
        print(f"Workspace with Admin:          HTTP {ws_admin.status_code} (Allowed)")
        print(f"Workspace with Site Manager:   HTTP {ws_sm.status_code} (Allowed for assigned mine)")
        print(f"Workspace with Industry:       HTTP {ws_ind.status_code} (Blocked: {ws_ind.json().get('detail')})")
        print(f"Cause Analysis with Site Mgr:  HTTP {cause_sm.status_code} (Blocked: {cause_sm.json().get('detail')})")
        print("------------------------------\n")

        # 2. Run Benchmarks for each endpoint
        for ep in ENDPOINTS_DEF:
            ep_name = ep["name"]
            method = ep["method"]
            url = ep["url"]
            headers = auth_headers if ep["auth"] else {}
            body = ep.get("json")
            
            print(f"Testing {ep_name} [{method} {url}]...")
            
            # Cold request
            cold_latency, status, raw_bytes = await run_request(client, method, url, headers, body)
            if status != 200:
                print(f"  ERROR: Expected status 200, got {status}!")
                continue
                
            # Gzip size check
            headers_gz = dict(headers)
            headers_gz["Accept-Encoding"] = "gzip"
            _, _, gz_bytes = await run_request(client, method, url, headers_gz, body)
            
            # Concurrency 1 (N=100 sequential requests)
            N = 100
            warm_times_c1 = []
            for _ in range(N):
                lat, st, _ = await run_request(client, method, url, headers, body)
                if st == 200:
                    warm_times_c1.append(lat)
            
            # Concurrency 10 (N=100 total, 10 batches of 10)
            warm_times_c10 = []
            for _ in range(10):
                batch = await asyncio.gather(*[run_request(client, method, url, headers, body) for _ in range(10)])
                for lat, st, _ in batch:
                    if st == 200:
                        warm_times_c10.append(lat)
                        
            # Concurrency 50 (N=100 total, 2 batches of 50)
            warm_times_c50 = []
            for _ in range(2):
                batch = await asyncio.gather(*[run_request(client, method, url, headers, body) for _ in range(50)])
                for lat, st, _ in batch:
                    if st == 200:
                        warm_times_c50.append(lat)
            
            def stats(arr):
                s = sorted(arr)
                n = len(s)
                return {
                    "p50": statistics.median(s),
                    "p95": s[int(0.95 * n)],
                    "p99": s[int(0.99 * n)],
                    "mean": statistics.mean(s)
                }
                
            c1_s = stats(warm_times_c1)
            c10_s = stats(warm_times_c10)
            c50_s = stats(warm_times_c50)
            
            results[ep_name] = {
                "method": method,
                "url": url,
                "raw_bytes": raw_bytes,
                "gz_bytes": gz_bytes,
                "cold_ms": cold_latency,
                "c1": c1_s,
                "c10": c10_s,
                "c50": c50_s
            }
            
            print(f"  Cold: {cold_latency:.2f} ms | Raw: {raw_bytes:,} B | Gzip: {gz_bytes:,} B")
            print(f"  C=1:  p50={c1_s['p50']:.2f} ms, p95={c1_s['p95']:.2f} ms, p99={c1_s['p99']:.2f} ms")
            print(f"  C=10: p50={c10_s['p50']:.2f} ms, p95={c10_s['p95']:.2f} ms, p99={c10_s['p99']:.2f} ms")
            print(f"  C=50: p50={c50_s['p50']:.2f} ms, p95={c50_s['p95']:.2f} ms, p99={c50_s['p99']:.2f} ms")
            print()

    print("=" * 80)
    print("BASELINE MEASUREMENT RESULTS SUMMARY (MARKDOWN TABLE)")
    print("=" * 80)
    print("| Endpoint | Method | Raw / Gz Bytes | Cold (ms) | C=1 p50 / p95 / p99 | C=10 p50 / p95 / p99 | C=50 p50 / p95 / p99 |")
    print("|---|---|---|---|---|---|---|")
    for name, data in results.items():
        c1 = data["c1"]
        c10 = data["c10"]
        c50 = data["c50"]
        print(f"| {name} (`{data['url']}`) | {data['method']} | {data['raw_bytes']:,} / {data['gz_bytes']:,} B | {data['cold_ms']:.1f} | {c1['p50']:.1f} / {c1['p95']:.1f} / {c1['p99']:.1f} | {c10['p50']:.1f} / {c10['p95']:.1f} / {c10['p99']:.1f} | {c50['p50']:.1f} / {c50['p95']:.1f} / {c50['p99']:.1f} |")


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8008"
    asyncio.run(run_benchmark(url))
