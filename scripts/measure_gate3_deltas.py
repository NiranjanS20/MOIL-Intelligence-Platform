"""Measure Gate 3 deltas:
1. Logging cost delta (5 interleaved rounds x 40 reqs, sync httpx.Client Keep-Alive):
   Noisy Uvicorn (access_log=True, log_level='info', per-request [TIMING] print)
   vs Silent Live Backend (port 8000, access_log=False, LOG_LEVEL=WARNING).
2. CORS OPTIONS preflight & cold mine select wall time (Playwright Chromium):
   - Cross-origin http://127.0.0.1:4173 -> http://localhost:8000 (cold #1, verifies Access-Control-Max-Age: 600)
   - Cross-origin http://127.0.0.1:4173 -> http://localhost:8000 (subsequent mine switch, preflight cached -> 0 OPTIONS)
   - Same-origin Vite dev proxy http://127.0.0.1:5173/ -> /api/... (0 OPTIONS on cold mine select)
3. UI verification of offline-baseline weather label & Step rounding on What-If.
"""
import os
import sys
import time
import statistics
import subprocess
import httpx
from playwright.sync_api import sync_playwright

FRONTEND_PREVIEW = "http://127.0.0.1:4173"
BACKEND_URL = "http://127.0.0.1:8000"

NOISY_SRV = '''
import sys, os
sys.path.insert(0, os.path.abspath("."))
from fastapi import Request
from app.main import app
import uvicorn

@app.middleware("http")
async def noisy_timing_print(request: Request, call_next):
    t0 = __import__("time").perf_counter()
    resp = await call_next(request)
    dt = (__import__("time").perf_counter() - t0) * 1000
    print(f"[TIMING] {request.method} {request.url.path} - {resp.status_code} - {dt:.2f}ms", flush=True)
    return resp

uvicorn.run(app, host="127.0.0.1", port=8036, log_level="info", access_log=True)
'''


def wait_up(url: str, timeout_s: float = 15.0):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout_s:
        try:
            r = httpx.get(url, timeout=0.5)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for {url}")


def bench_logging_delta(hdrs: dict):
    tmp = os.path.abspath("scripts/_noisy_srv_tmp.py")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(NOISY_SRV)
    p = subprocess.Popen(
        [sys.executable, tmp],
        cwd=os.path.abspath("backend"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_up("http://127.0.0.1:8036/api/v1/health")
        rounds = 5
        per_round = 40
        noisy_h, silent_h = [], []
        noisy_w, silent_w = [], []

        with httpx.Client(timeout=5.0) as c_noisy, httpx.Client(timeout=5.0) as c_silent:
            for c in (c_noisy, c_silent):
                base = "http://127.0.0.1:8036" if c is c_noisy else "http://127.0.0.1:8000"
                for _ in range(15):
                    c.get(f"{base}/api/v1/health")
                    c.get(f"{base}/api/v1/mines/dongri-buzurg/workspace", headers=hdrs)

            for r in range(rounds):
                order = [("noisy", c_noisy, "http://127.0.0.1:8036"), ("silent", c_silent, "http://127.0.0.1:8000")]
                if r % 2 == 1:
                    order.reverse()
                for label, client, base in order:
                    for _ in range(per_round):
                        t0 = time.perf_counter()
                        res = client.get(f"{base}/api/v1/health")
                        t1 = time.perf_counter()
                        assert res.status_code == 200
                        (noisy_h if label == "noisy" else silent_h).append((t1 - t0) * 1000)

                        t0 = time.perf_counter()
                        res = client.get(f"{base}/api/v1/mines/dongri-buzurg/workspace", headers=hdrs)
                        t1 = time.perf_counter()
                        assert res.status_code == 200
                        (noisy_w if label == "noisy" else silent_w).append((t1 - t0) * 1000)

        def stats(arr):
            s = sorted(arr)
            return statistics.median(s), s[int(0.95 * (len(s) - 1))]

        nh50, nh95 = stats(noisy_h)
        sh50, sh95 = stats(silent_h)
        nw50, nw95 = stats(noisy_w)
        sw50, sw95 = stats(silent_w)

        print("=" * 92)
        print("1. LOGGING COST DELTA (sync httpx.Client Keep-Alive, 5 interleaved rounds x 40 = 200 reqs)")
        print("=" * 92)
        print(f"  /health    NOISY  (access_log=True + print)  : p50={nh50:.3f} ms | p95={nh95:.3f} ms")
        print(f"  /health    SILENT (access_log=False, WARN)   : p50={sh50:.3f} ms | p95={sh95:.3f} ms")
        print(f"  /health    Delta                             : {sh50 - nh50:+.3f} ms p50 ({nh50 - sh50:.3f} ms saved)")
        print("-" * 92)
        print(f"  /workspace NOISY  (access_log=True + print)  : p50={nw50:.3f} ms | p95={nw95:.3f} ms")
        print(f"  /workspace SILENT (access_log=False, WARN)   : p50={sw50:.3f} ms | p95={sw95:.3f} ms")
        print(f"  /workspace Delta                             : {sw50 - nw50:+.3f} ms p50 ({nw50 - sw50:.3f} ms saved)")
        print("=" * 92)
    finally:
        p.terminate()
        p.wait(timeout=3)
        if os.path.exists(tmp):
            os.remove(tmp)


def measure_cold_mine(page, cdp, target_url: str, clear_storage: bool = False):
    options_reqs = []
    api_reqs = []
    max_age_headers = []

    def on_req(params):
        req = params.get("request", {})
        url = req.get("url", "")
        method = req.get("method", "")
        if "/api/v1/" in url:
            if method == "OPTIONS":
                options_reqs.append(url)
            else:
                api_reqs.append((method, url))

    def on_resp(params):
        resp = params.get("response", {})
        url = resp.get("url", "")
        if "/api/v1/" in url:
            hdrs = {k.lower(): v for k, v in (resp.get("headers") or {}).items()}
            if "access-control-max-age" in hdrs:
                max_age_headers.append(hdrs["access-control-max-age"])

    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    try:
        t0 = time.perf_counter()
        with page.expect_response(lambda resp: "/mines/" in resp.url and "/corrective-action" in resp.url, timeout=20000):
            page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(300)
        ms = (time.perf_counter() - t0) * 1000
    finally:
        cdp.remove_listener("Network.requestWillBeSent", on_req)
        cdp.remove_listener("Network.responseReceived", on_resp)
    return ms, options_reqs, api_reqs, max_age_headers


def bench_cors_and_proxy(token: str):
    # First check cross-origin cold #1 + cached preflight #2 (same context)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # Cross-Origin #1 (fresh context, cold browser preflight cache)
        ctx = browser.new_context()
        page = ctx.new_page()
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")
        page.add_init_script(f"localStorage.setItem('moil_auth_token', '{token}');")

        ms1, opts1, apis1, max_ages1 = measure_cold_mine(
            page, cdp, f"{FRONTEND_PREVIEW}/?route=workspace/dongri-buzurg"
        )
        # Immediate clear client memory + reload cold-data (simulating hard revisit/second mine with warm CORS cache & max_age=600)
        ms2, opts2, apis2, _ = measure_cold_mine(
            page, cdp, f"{FRONTEND_PREVIEW}/?route=workspace/tirodi"
        )

        # Verify weather badge renders and offline-baseline UI shows amber Fallback Baseline label
        weather_text_live_or_fb = page.locator("text=/Fallback Baseline|OFFLINE BASELINE|LAST-KNOWN-GOOD|LIVE STREAM/i").first.inner_text()

        # Verify offline-baseline badge specifically when /weather returns isLive:false
        ctx_off = browser.new_context()
        page_off = ctx_off.new_page()
        page_off.add_init_script(f"localStorage.setItem('moil_auth_token', '{token}');")
        page_off.route("**/api/v1/weather/**", lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body='{"temp":31.4,"feelsLike":34.2,"humidity":68,"rainfallMm":4.2,"weatherCondition":"Partly Cloudy","weatherIcon":"02d","windSpeedKmh":14.5,"city":"Dongri Buzurg Station","isLive":false,"stale":true,"source":"MOIL Station Baseline (Offline)","lastUpdated":"Fallback Baseline (Offline)"}'
        ))
        page_off.goto(f"{FRONTEND_PREVIEW}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        off_badge = page_off.locator("text=Fallback Baseline (Offline)").first
        off_badge.wait_for(timeout=15000)
        off_classes = off_badge.locator("xpath=..").get_attribute("class") or ""
        ctx_off.close()
        ctx.close()

        # Now start Vite Dev Proxy server on 5173 (VITE_API_BASE_URL=/api/v1) for Same-Origin test
        env = os.environ.copy()
        env["PATH"] = r"C:\Program Files\nodejs;" + env.get("PATH", "")
        env["VITE_API_BASE_URL"] = "/api/v1"
        vite_proc = subprocess.Popen(
            ["cmd.exe", "/c", "npx vite --host 127.0.0.1 --port 5173 --strictPort"],
            cwd=os.path.abspath("frontend"),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_up("http://127.0.0.1:5173/", timeout_s=20.0)
            ctx_proxy = browser.new_context()
            page_proxy = ctx_proxy.new_page()
            cdp_proxy = ctx_proxy.new_cdp_session(page_proxy)
            cdp_proxy.send("Network.enable")
            page_proxy.add_init_script(f"localStorage.setItem('moil_auth_token', '{token}');")

            ms_proxy, opts_proxy, apis_proxy, _ = measure_cold_mine(
                page_proxy, cdp_proxy, "http://127.0.0.1:5173/?route=workspace/dongri-buzurg"
            )
            ctx_proxy.close()
        finally:
            vite_proc.terminate()
            try:
                vite_proc.wait(timeout=4)
            except Exception:
                vite_proc.kill()
        browser.close()

    print("\n" + "=" * 92)
    print("2. CORS PREFLIGHT & SAME-ORIGIN PROXY MEASUREMENT (Playwright Chromium)")
    print("=" * 92)
    print(f"  Cross-origin cold #1 (4173 -> 8000): {ms1:.1f} ms | OPTIONS={len(opts1)} | API={len(apis1)} | max-age={max_ages1[:1]}")
    print(f"  Cross-origin mine #2 (tirodi, warm preflight cache): {ms2:.1f} ms | OPTIONS={len(opts2)} | API={len(apis2)}")
    print(f"  Same-origin Vite proxy (5173 /api -> 8000) cold #1 : {ms_proxy:.1f} ms | OPTIONS={len(opts_proxy)} | API={len(apis_proxy)}")
    print(f"  UI Weather Badge (live preview): {weather_text_live_or_fb!r}")
    print(f"  UI Weather Badge (offline mode): 'Fallback Baseline (Offline)' | amber={'amber' in off_classes}")
    print(f"  Vite Proxy first 2 API URLs    : {[u for _, u in apis_proxy[:2]]}")
    print("=" * 92)


if __name__ == "__main__":
    r = httpx.post(f"{BACKEND_URL}/api/v1/auth/login", json={"username": "admin", "password": "admin123"}, timeout=5.0)
    r.raise_for_status()
    tok = r.json()["token"]
    if "--cors-only" not in sys.argv:
        bench_logging_delta({"Authorization": f"Bearer {tok}"})
    bench_cors_and_proxy(tok)
