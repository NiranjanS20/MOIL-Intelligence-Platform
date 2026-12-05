"""
In-Browser Measurement via Playwright + Chrome DevTools Protocol (CDP):
1. Captures exact browser-downloaded assets (DevTools transferSize) on:
   (a) First load (full page load with images & media settled)
   (b) Opening Workspace & Prospectivity tab (Dongri Buzurg)
2. Measures true Client L1 time-to-data in-browser using performance.now():
   - Measures cold mine switch to Tirodi (waiting for all network API responses + React DOM commit + rAF paint)
   - Measures revisit to Dongri Buzurg (L1 cache hit in apiClient.ts -> React DOM commit + rAF paint)
   - Verifies exact count of new /api/v1/mines/* network calls fired on revisit (must be 0!).
"""
import time
import httpx
from playwright.sync_api import sync_playwright

FRONTEND_URL = "http://127.0.0.1:4173"
BACKEND_URL = "http://127.0.0.1:8000"


def login_token(username: str = "admin", password: str = "admin123") -> str:
    r = httpx.post(f"{BACKEND_URL}/api/v1/auth/login", json={"username": username, "password": password}, timeout=5.0)
    r.raise_for_status()
    return r.json()["token"]


def collect_cdp_transfers(cdp_events: dict):
    items = []
    for _, info in cdp_events.items():
        if "url" not in info:
            continue
        url = info["url"]
        if url.startswith("data:") or url.startswith("blob:"):
            continue
        items.append({
            "url": url,
            "type": info.get("type", "Other"),
            "status": info.get("status", 0),
            "mime": info.get("mimeType", ""),
            "transfer_bytes": info.get("encodedDataLength", 0),
        })
    items.sort(key=lambda x: -x["transfer_bytes"])
    return items


def attach_cdp_tracker(cdp):
    reqs = {}

    def on_req(params):
        rid = params["requestId"]
        reqs[rid] = {"url": params["request"]["url"], "type": params.get("type", "Other")}

    def on_resp(params):
        rid = params["requestId"]
        entry = reqs.setdefault(rid, {})
        resp = params["response"]
        entry["url"] = resp.get("url", entry.get("url", ""))
        entry["status"] = resp.get("status", 0)
        entry["mimeType"] = resp.get("mimeType", "")

    def on_fin(params):
        rid = params["requestId"]
        entry = reqs.setdefault(rid, {})
        entry["encodedDataLength"] = int(params.get("encodedDataLength", 0))

    cdp.send("Network.enable")
    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    cdp.on("Network.loadingFinished", on_fin)
    return reqs


def main():
    token = login_token()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # ------------------------------------------------------------------
        # 1. Measure First Load (Fresh Incognito Context, Cache Disabled)
        # ------------------------------------------------------------------
        ctx1 = browser.new_context()
        page1 = ctx1.new_page()
        cdp1 = ctx1.new_cdp_session(page1)
        cdp1.send("Network.setCacheDisabled", {"cacheDisabled": True})
        reqs1 = attach_cdp_tracker(cdp1)

        page1.goto(FRONTEND_URL, wait_until="load", timeout=30000)
        # Scroll through landing page & wait for lazy images/video ranges to download
        page1.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page1.wait_for_timeout(2500)

        first_load_items = collect_cdp_transfers(reqs1)
        total_first_bytes = sum(x["transfer_bytes"] for x in first_load_items)
        print("=" * 95)
        print(f"1. BROWSER FIRST LOAD ASSETS ({FRONTEND_URL}/)")
        print(f"   Requests: {len(first_load_items)} | Total Transferred: {total_first_bytes:,} B ({total_first_bytes/1024/1024:.2f} MB)")
        print("-" * 95)
        for it in first_load_items[:20]:
            short_url = it["url"].replace(FRONTEND_URL, "")
            print(f"   {it['transfer_bytes']:>10,} B | {it['status']:>3} | {it['type']:<10} | {short_url}")
        ctx1.close()

        # ------------------------------------------------------------------
        # 2. Measure Workspace + Prospectivity Tab + Client L1 Cold vs Revisit
        # ------------------------------------------------------------------
        ctx2 = browser.new_context()
        page2 = ctx2.new_page()
        page2.add_init_script(f"localStorage.setItem('moil_auth_token', '{token}');")
        cdp2 = ctx2.new_cdp_session(page2)

        # Track network requests hitting backend /api/v1/mines/ directly
        mine_api_hits = []
        def on_api_req(req):
            if "/api/v1/mines/" in req.url:
                mine_api_hits.append(req.url.split("/api/v1/")[1])
        page2.on("request", on_api_req)

        # Cold load Dongri Buzurg workspace and wait for all 5 API responses
        with page2.expect_response(lambda r: "/mines/dongri-buzurg/corrective-action" in r.url and r.status == 200):
            page2.goto(f"{FRONTEND_URL}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        page2.wait_for_timeout(500)

        # Open Prospectivity tab and track newly downloaded assets
        reqs_prosp = attach_cdp_tracker(cdp2)
        reqs_prosp.clear()
        page2.locator("button:has-text('Prospectivity')").first.click()
        page2.wait_for_timeout(3500)

        prosp_items = collect_cdp_transfers(reqs_prosp)
        total_prosp_bytes = sum(x["transfer_bytes"] for x in prosp_items)
        print("\n" + "=" * 95)
        print("2. BROWSER ASSETS ON OPENING PROSPECTIVITY TAB (Dongri Buzurg)")
        print(f"   Requests: {len(prosp_items)} | Total Transferred: {total_prosp_bytes:,} B ({total_prosp_bytes/1024/1024:.2f} MB)")
        print("-" * 95)
        for it in prosp_items[:20]:
            short_url = it["url"].replace(FRONTEND_URL, "").replace(BACKEND_URL, "<api>")
            print(f"   {it['transfer_bytes']:>10,} B | {it['status']:>3} | {it['type']:<10} | {short_url}")

        # Return to Overview before measuring mine-switch Cold vs Revisit
        page2.locator("button:has-text('Overview')").first.click()
        page2.wait_for_timeout(300)

        # --- Measure COLD switch to Tirodi (fetch -> React state -> rAF paint) ---
        hits_before_tirodi = len(mine_api_hits)
        tirodi_start = page2.evaluate("performance.now()")
        # Open mine selector & click Tirodi while waiting for all Tirodi endpoints
        page2.locator("button:has-text('Dongri Buzurg')").first.click()
        tirodi_btn = page2.locator("button:has-text('Tirodi')").first

        with page2.expect_response(lambda r: "/mines/tirodi/workspace" in r.url), \
             page2.expect_response(lambda r: "/mines/tirodi/forecasting" in r.url), \
             page2.expect_response(lambda r: "/mines/tirodi/shortfall" in r.url), \
             page2.expect_response(lambda r: "/mines/tirodi/cause-analysis" in r.url), \
             page2.expect_response(lambda r: "/mines/tirodi/corrective-action" in r.url):
            t0_click_tirodi = page2.evaluate("performance.now()")
            tirodi_btn.click()

        # Wait for React state commit & next animation frame paint after API response settles
        tirodi_total_ms = page2.evaluate(f"""() => new Promise(resolve => {{
            requestAnimationFrame(() => requestAnimationFrame(() => resolve(performance.now() - {t0_click_tirodi})));
        }})""")
        hits_tirodi = mine_api_hits[hits_before_tirodi:]

        # --- Measure REVISIT back to Dongri Buzurg (L1 cache hit -> React state -> rAF paint) ---
        hits_before_revisit = len(mine_api_hits)
        page2.locator("button:has-text('Tirodi')").first.click()
        db_btn = page2.locator("button:has-text('Dongri Buzurg')").last

        # Wait until DOM reflects Dongri Buzurg + two animation frames, then confirm zero network hits
        revisit_total_ms = page2.evaluate("""async () => {
            const btns = Array.from(document.querySelectorAll('button')).filter(b => b.textContent && b.textContent.includes('Dongri Buzurg'));
            const targetBtn = btns[btns.length - 1];
            const t0 = performance.now();
            targetBtn.click();
            await new Promise(resolve => {
                const waitDom = () => {
                    const hdr = Array.from(document.querySelectorAll('button')).find(b => b.textContent && b.textContent.includes('Dongri Buzurg') && b.textContent.includes('▾'));
                    if (hdr) {
                        requestAnimationFrame(() => requestAnimationFrame(resolve));
                    } else {
                        setTimeout(waitDom, 1);
                    }
                };
                waitDom();
            });
            return performance.now() - t0;
        }""")
        page2.wait_for_timeout(400)
        hits_revisit = mine_api_hits[hits_before_revisit:]

        # Also measure 5x cold vs revisit directly inside browser via window.fetch / L1
        print("\n" + "=" * 95)
        print("3. IN-BROWSER CLIENT L1 MEASUREMENT (Chrome performance.now: click -> fetch/cache -> state -> rAF paint)")
        print("=" * 95)
        print(f"   Cold Mine Switch (Dongri Buzurg -> Tirodi):   {tirodi_total_ms:.2f} ms | Network calls fired: {len(hits_tirodi)} {hits_tirodi}")
        print(f"   Warm Mine Revisit (Tirodi -> Dongri Buzurg):  {revisit_total_ms:.2f} ms | Network calls fired: {len(hits_revisit)} {hits_revisit}")
        print("=" * 95)

        ctx2.close()
        browser.close()


if __name__ == "__main__":
    main()
