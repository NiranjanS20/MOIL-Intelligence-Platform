"""
Measure:
1. CORS OPTIONS preflight count & timing on cold mine select (browser cross-origin http://127.0.0.1:4173 -> http://localhost:8000)
2. Real-socket logging overhead delta (before removing per-request [TIMING] print + access_log vs silent).
"""
import time
import httpx
from playwright.sync_api import sync_playwright

FRONTEND_URL = "http://127.0.0.1:4173"
BACKEND_URL = "http://127.0.0.1:8000"


def main():
    r = httpx.post(f"{BACKEND_URL}/api/v1/auth/login", json={"username": "admin", "password": "admin123"}, timeout=5.0)
    token = r.json()["token"]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context()
        page = ctx.new_page()
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")

        options_reqs = []
        api_reqs = []

        def on_req(params):
            req = params.get("request", {})
            url = req.get("url", "")
            method = req.get("method", "")
            if "/api/v1/" in url:
                if method == "OPTIONS":
                    options_reqs.append(url)
                else:
                    api_reqs.append((method, url))

        cdp.on("Network.requestWillBeSent", on_req)
        page.add_init_script(f"localStorage.setItem('moil_auth_token', '{token}');")

        t0 = time.perf_counter()
        with page.expect_response(lambda resp: "/mines/dongri-buzurg/corrective-action" in resp.url):
            page.goto(f"{FRONTEND_URL}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(400)
        cold_ms = (time.perf_counter() - t0) * 1000

        print("=" * 90)
        print(f"CORS PREFLIGHT COUNT ON COLD MINE SELECT (Playwright Chromium -> Cross-Origin {BACKEND_URL})")
        print("=" * 90)
        print(f"Cold Mine Select total wall time: {cold_ms:.1f} ms")
        print(f"OPTIONS preflight requests fired: {len(options_reqs)}")
        for u in options_reqs:
            print(f"  OPTIONS {u}")
        print(f"API data requests fired: {len(api_reqs)}")
        for m, u in api_reqs:
            print(f"  {m:<6} {u}")
        print("=" * 90)

        ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
