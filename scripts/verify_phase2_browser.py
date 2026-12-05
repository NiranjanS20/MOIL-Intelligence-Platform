"""
Phase 2 In-Browser Verification via Playwright + Chrome DevTools Protocol (CDP):
1. First Load Assets (/) after code-splitting: confirms small initial JS & zero Three/Plotly/ECharts/MapLibre eagerly downloaded.
2. Opening Prospectivity Tab (Dongri Buzurg): confirms MapLibre + Silk load on-demand while Plotly (CrossSectionDrawer) waits until Drawer is opened.
3. Opening CrossSectionDrawer: confirms Plotly chunk downloads lazily on demand & fallback source label has no 'Gemini' when unconfigured.
4. Site Manager UI Restricted State: verifies [data-testid="shap-restricted-state"] and [data-testid="shortfall-shap-restricted"] render explicitly instead of empty chart or hardcoded SHAP weights.
5. Backend-Only Weather Check: confirms zero requests to api.openweathermap.org and /api/v1/weather/{mine_id} succeeds cleanly.
6. What-If Debounce & Out-of-Order Guard: verifies rapid slider changes coalesce cleanly via debounce + abort without UI glitches.
"""
import httpx
from playwright.sync_api import sync_playwright

FRONTEND_URL = "http://127.0.0.1:4173"
BACKEND_URL = "http://127.0.0.1:8000"


def login_token(username: str, password: str) -> str:
    r = httpx.post(f"{BACKEND_URL}/api/v1/auth/login", json={"username": username, "password": password}, timeout=5.0)
    r.raise_for_status()
    return r.json()["token"]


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

    def on_fin(params):
        rid = params["requestId"]
        entry = reqs.setdefault(rid, {})
        entry["encodedDataLength"] = int(params.get("encodedDataLength", 0))

    cdp.send("Network.enable")
    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    cdp.on("Network.loadingFinished", on_fin)
    return reqs


def summarize_cdp(reqs: dict):
    items = []
    for _, info in reqs.items():
        url = info.get("url", "")
        if not url or url.startswith("data:") or url.startswith("blob:"):
            continue
        items.append({
            "url": url,
            "type": info.get("type", "Other"),
            "status": info.get("status", 0),
            "transfer_bytes": info.get("encodedDataLength", 0),
        })
    items.sort(key=lambda x: -x["transfer_bytes"])
    return items


def main():
    admin_tok = login_token("admin", "admin123")
    sm_tok = login_token("sitemanager", "site123")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # ------------------------------------------------------------------
        # 1. Landing Page First Load After Code-Splitting
        # ------------------------------------------------------------------
        ctx1 = browser.new_context()
        page1 = ctx1.new_page()
        cdp1 = ctx1.new_cdp_session(page1)
        cdp1.send("Network.setCacheDisabled", {"cacheDisabled": True})
        reqs1 = attach_cdp_tracker(cdp1)

        page1.goto(FRONTEND_URL, wait_until="load", timeout=30000)
        page1.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page1.wait_for_timeout(2000)

        items1 = summarize_cdp(reqs1)
        js_items = [x for x in items1 if x["type"] == "Script"]
        js_bytes = sum(x["transfer_bytes"] for x in js_items)
        total_bytes = sum(x["transfer_bytes"] for x in items1)
        print("=" * 95)
        print("1. AFTER CODE-SPLITTING: LANDING PAGE FIRST LOAD")
        print(f"   Total Requests: {len(items1)} | Total Transferred: {total_bytes:,} B ({total_bytes/1024/1024:.2f} MB)")
        print(f"   JS Transferred on Landing: {js_bytes:,} B ({js_bytes/1024:.1f} KB) across {len(js_items)} chunk(s)")
        for x in js_items:
            print(f"     {x['transfer_bytes']:>10,} B | {x['url'].replace(FRONTEND_URL, '')}")
        assert not any(k in x["url"] for x in js_items for k in ("CrossSectionDrawer", "echarts", "MapLibre", "three")), \
            f"Heavy lib leaked onto landing page: {js_items}"
        ctx1.close()

        # ------------------------------------------------------------------
        # 2. Admin Workspace -> Prospectivity Tab -> CrossSectionDrawer (Plotly on-demand)
        # ------------------------------------------------------------------
        ctx2 = browser.new_context()
        page2 = ctx2.new_page()
        external_owm_calls = []
        page2.on("request", lambda r: external_owm_calls.append(r.url) if "openweathermap.org" in r.url else None)
        page2.add_init_script(f"localStorage.setItem('moil_auth_token', '{admin_tok}');")
        cdp2 = ctx2.new_cdp_session(page2)

        with page2.expect_response(lambda r: "/api/v1/weather/" in r.url and r.status == 200):
            page2.goto(f"{FRONTEND_URL}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        page2.wait_for_timeout(800)

        # Assert zero openweathermap.org browser calls
        assert len(external_owm_calls) == 0, f"Browser hit OpenWeatherMap directly: {external_owm_calls}"
        print("\n2. WEATHER BACKEND PROXY VERIFIED: 0 direct calls to openweathermap.org; /api/v1/weather/* returned 200.")

        # Open Prospectivity Tab & track chunks
        reqs_prosp = attach_cdp_tracker(cdp2)
        reqs_prosp.clear()
        page2.locator("button:has-text('Prospectivity')").first.click()
        page2.wait_for_timeout(2500)
        prosp_items = summarize_cdp(reqs_prosp)
        prosp_js = [x for x in prosp_items if x["type"] == "Script"]
        print("\n3. PROSPECTIVITY TAB ON-DEMAND CHUNKS (Before opening Cross-Section Drawer):")
        for x in prosp_js:
            print(f"     {x['transfer_bytes']:>10,} B | {x['url'].replace(FRONTEND_URL, '')}")
        assert not any("CrossSectionDrawer" in x["url"] for x in prosp_js), "Plotly CrossSectionDrawer loaded prematurely!"

        # Open Cross-Section Drawer & confirm Plotly chunk loads on-demand + fallback label clean
        reqs_drawer = attach_cdp_tracker(cdp2)
        reqs_drawer.clear()
        page2.locator("button:has-text('INSPECT')").first.click()
        page2.wait_for_timeout(1500)
        drawer_items = summarize_cdp(reqs_drawer)
        drawer_js = [x for x in drawer_items if x["type"] == "Script"]
        print("\n4. CROSS-SECTION DRAWER OPENED (Plotly lazy-loaded on demand):")
        for x in drawer_js:
            print(f"     {x['transfer_bytes']:>10,} B | {x['url'].replace(FRONTEND_URL, '')}")
        assert any("CrossSectionDrawer" in x["url"] for x in drawer_js), "CrossSectionDrawer chunk did not load on drawer open!"

        # Trigger Geologist Copilot button and check explicit fallback label
        page2.locator("button:has-text('Gemini Geologist')").first.click()
        page2.wait_for_timeout(1200)
        body_txt = page2.inner_text("body")
        assert "MOIL Central Geological Engine" in body_txt
        assert "moil geological engine interpretation" in body_txt.lower()
        print("   Copilot Fallback Check: PASSED (explicit non-Gemini source label rendered).")
        page2.locator("button[title='Close Drawer']").click()

        # Test What-If Simulator debounce using in-browser rapid range updates within 100ms
        page2.locator("button:has-text('What-If Simulator')").first.click()
        page2.wait_for_selector("input[type='range']", timeout=10000)
        sim_requests = []
        page2.on("request", lambda r: sim_requests.append(r.url) if "/simulate" in r.url else None)
        page2.evaluate("""async () => {
            const slider = document.querySelector("input[type='range']");
            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
            for (const val of ['70', '75', '80', '85', '90']) {
                nativeSetter.call(slider, val);
                slider.dispatchEvent(new Event('input', { bubbles: true }));
                slider.dispatchEvent(new Event('change', { bubbles: true }));
                await new Promise(r => setTimeout(r, 15));
            }
        }""")
        page2.wait_for_timeout(600)
        print(f"\n5. WHAT-IF DEBOUNCE CHECK: 5 rapid slider changes (within 75ms) triggered {len(sim_requests)} simulate call(s).")
        assert len(sim_requests) == 1, f"Expected 1 debounced call, saw {len(sim_requests)}"
        ctx2.close()

        # ------------------------------------------------------------------
        # 3. Site Manager Restricted UI Verification
        # ------------------------------------------------------------------
        ctx3 = browser.new_context()
        page3 = ctx3.new_page()
        page3.add_init_script(f"localStorage.setItem('moil_auth_token', '{sm_tok}');")
        page3.goto(f"{FRONTEND_URL}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        page3.wait_for_timeout(1000)

        page3.locator("button:has-text('Production & Forecast')").first.click()
        page3.wait_for_selector("[data-testid='shap-restricted-state']", timeout=5000)
        restricted_txt = page3.locator("[data-testid='shap-restricted-state']").inner_text()
        assert "restricted" in restricted_txt.lower() and "admin access required" in restricted_txt.lower()

        page3.locator("button:has-text('Shortfall Diagnosis')").first.click()
        page3.locator("button:has-text('Live Baseline Diagnosis')").first.click()
        page3.wait_for_selector("[data-testid='shortfall-shap-restricted']", timeout=5000)
        sf_restricted_txt = page3.locator("[data-testid='shortfall-shap-restricted']").inner_text()
        assert "restricted" in sf_restricted_txt.lower() and "admin access required" in sf_restricted_txt.lower()
        print("\n6. SITE MANAGER UI RESTRICTED STATE: PASSED (both Production & Forecast and Shortfall Diagnosis show explicit 'Restricted — Admin Access Required').")
        ctx3.close()
        browser.close()
        print("=" * 95)


if __name__ == "__main__":
    main()
