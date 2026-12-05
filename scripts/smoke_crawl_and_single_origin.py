"""
1. Single-Origin Cold Mine Select measurement on http://127.0.0.1:8000 (OPTIONS count & wall time)
   + Cache-Control header check on index.html, hashed /assets/*.js, and /static raster.
2. Comprehensive Multi-Role Playwright Smoke Crawl (admin, site_manager, industry_viewer):
   Visits every route and every tab per role. Asserts:
   - Zero 4xx/5xx HTTP responses from backend/app
   - Zero console.error / pageerror
   - Zero .material-symbols-outlined elements rendering as literal fallback text
3. Scans frontend/ and backend/ for leftover references to replaced png/jpg/mp4 filenames.
"""
import glob
import os
import re
import time
import httpx
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:8000"

# Icons included in subset material-symbols-outlined.woff2
# Let's load exact list by inspecting scripts/optimize_assets.py dynamically
def get_subset_icon_names() -> set[str]:
    import sys
    sys.path.insert(0, os.path.abspath("scripts"))
    from optimize_assets import collect_material_icons
    return set(collect_material_icons())


def login_token(username: str, password: str) -> str:
    r = httpx.post(f"{BASE_URL}/api/v1/auth/login", json={"username": username, "password": password}, timeout=5.0)
    r.raise_for_status()
    return r.json()["token"]


def check_icons_and_dom(page, subset_icons: set[str], label: str) -> tuple[int, list[str]]:
    res = page.evaluate("""(validIcons) => {
        const validSet = new Set(validIcons);
        const els = Array.from(document.querySelectorAll('.material-symbols-outlined'));
        const bad = [];
        for (const el of els) {
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') continue;
            const rect = el.getBoundingClientRect();
            if (rect.width === 0 && rect.height === 0) continue;
            const txt = (el.textContent || '').trim();
            if (!txt) continue;
            const fs = parseFloat(style.fontSize) || 24;
            const ff = style.fontFamily || '';
            const missingInSubset = !validSet.has(txt);
            const tooWide = rect.width > (fs * 1.9 + 6);
            if (!ff.includes('Material Symbols Outlined') || missingInSubset || tooWide) {
                bad.push(`${txt} (w=${rect.width.toFixed(1)}, fs=${fs.toFixed(1)}, subset=${!missingInSubset}, ff=${ff})`);
            }
        }
        return {
            fontLoaded: document.fonts.check('24px "Material Symbols Outlined"'),
            totalVisible: els.length,
            bad
        };
    }""", list(subset_icons))
    return res["totalVisible"], [f"[{label}] {b}" for b in res["bad"]]


def measure_single_origin_cold_select(admin_token: str):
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
        page.add_init_script(f"localStorage.setItem('moil_auth_token', '{admin_token}');")

        t0 = time.perf_counter()
        with page.expect_response(lambda r: "/api/v1/mines/dongri-buzurg/corrective-action" in r.url and r.status == 200, timeout=20000):
            page.goto(f"{BASE_URL}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(400)
        cold_ms = (time.perf_counter() - t0) * 1000

        ctx.close()
        browser.close()

    # Check static headers directly
    hashed_js = os.path.basename(glob.glob("frontend/dist/assets/index-*.js")[0])
    r_index = httpx.get(f"{BASE_URL}/", timeout=5.0)
    r_js = httpx.get(f"{BASE_URL}/assets/{hashed_js}", timeout=5.0)
    r_webp = httpx.get(f"{BASE_URL}/assets/dongri-buzurg-mine.webp", timeout=5.0)
    static_files = [f for f in os.listdir("data/processed") if f.endswith(".json") or f.endswith(".png")]
    r_st = httpx.get(f"{BASE_URL}/static/{static_files[0]}", timeout=5.0) if static_files else None

    print("=" * 94)
    print("1. SINGLE-ORIGIN FASTAPI SPA & COLD MINE SELECT BENCHMARK (Playwright Chromium -> 127.0.0.1:8000)")
    print("=" * 94)
    print(f"  Cold Mine Select wall time : {cold_ms:.1f} ms")
    print(f"  OPTIONS preflights fired   : {len(options_reqs)}")
    print(f"  API requests fired         : {len(api_reqs)}")
    for m, u in api_reqs:
        print(f"    {m:<6} {u.replace(BASE_URL, '')}")
    print(f"  GET /                      : status={r_index.status_code} | Cache-Control={r_index.headers.get('cache-control')}")
    print(f"  GET /assets/{hashed_js:<20} : status={r_js.status_code} | Cache-Control={r_js.headers.get('cache-control')}")
    print(f"  GET /assets/dongri...webp  : status={r_webp.status_code} | Cache-Control={r_webp.headers.get('cache-control')} | ETag={bool(r_webp.headers.get('etag'))}")
    if r_st is not None:
        print(f"  GET /static/{static_files[0]:<14} : status={r_st.status_code} | Cache-Control={r_st.headers.get('cache-control')} | ETag={bool(r_st.headers.get('etag'))}")


def run_smoke_crawl(subset_icons: set[str]):
    admin_tok = login_token("admin", "admin123")
    sm_tok = login_token("sitemanager", "site123")
    iv_tok = login_token("industry", "industry123")

    bad_responses = []
    console_errors = []
    page_errors = []
    icon_failures = []
    visited = []

    def attach_monitors(page, context_label: str):
        page.on("response", lambda r: (
            bad_responses.append(f"[{context_label}] HTTP {r.status} {r.request.method} {r.url}")
            if r.url.startswith(BASE_URL) and r.status >= 400 else None
        ))
        page.on("console", lambda msg: (
            console_errors.append(f"[{context_label}] console.{msg.type}: {msg.text}")
            if msg.type == "error" else None
        ))
        page.on("pageerror", lambda exc: page_errors.append(f"[{context_label}] pageerror: {exc}"))

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # --- Role 0: Public routes (landing + login) ---
        ctx0 = browser.new_context(viewport={"width": 1440, "height": 900})
        p0 = ctx0.new_page()
        attach_monitors(p0, "public")
        for rname in ("landing", "login"):
            p0.goto(f"{BASE_URL}/?route={rname}", wait_until="domcontentloaded", timeout=30000)
            p0.wait_for_timeout(700)
            cnt, bad = check_icons_and_dom(p0, subset_icons, f"public:{rname}")
            icon_failures.extend(bad)
            visited.append(f"public:{rname} (icons={cnt})")
        ctx0.close()

        # --- Role 1: ADMIN (all Admin Control Center tabs + Mine Selection + all 10 Workspace tabs) ---
        ctx1 = browser.new_context(viewport={"width": 1440, "height": 900})
        p1 = ctx1.new_page()
        p1.add_init_script(f"localStorage.setItem('moil_auth_token', '{admin_tok}');")
        attach_monitors(p1, "admin")

        p1.goto(f"{BASE_URL}/?route=admin-control-center", wait_until="domcontentloaded", timeout=30000)
        p1.wait_for_timeout(1200)
        admin_tabs = [
            "Portfolio Analytics & Intelligence",
            "Mine Network Roster",
            "Risk & Alert Command",
            "Statutory Compliance",
            "Reports & Dossiers",
            "Prospectivity & Confidence",
        ]
        for tab_label in admin_tabs:
            p1.locator(f"button:has-text('{tab_label}')").first.click()
            p1.wait_for_timeout(600)
            cnt, bad = check_icons_and_dom(p1, subset_icons, f"admin-cc:{tab_label}")
            icon_failures.extend(bad)
            visited.append(f"admin-cc:{tab_label} (icons={cnt})")

        p1.goto(f"{BASE_URL}/?route=mine-selection", wait_until="domcontentloaded", timeout=30000)
        p1.wait_for_timeout(800)
        cnt, bad = check_icons_and_dom(p1, subset_icons, "admin:mine-selection")
        icon_failures.extend(bad)
        visited.append(f"admin:mine-selection (icons={cnt})")

        p1.goto(f"{BASE_URL}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        p1.wait_for_timeout(1200)
        ws_admin_tabs = [
            "Overview",
            "Site Intelligence & Pulse",
            "Prospectivity",
            "Production & Forecast",
            "Shortfall Diagnosis",
            "Corrective Actions",
            "Alerts",
            "What-If Simulator",
            "Portfolio View",
            "Customer View",
        ]
        for tab_label in ws_admin_tabs:
            btn = p1.locator(f"aside button:has-text('{tab_label}'), nav button:has-text('{tab_label}')").first
            btn.click()
            p1.wait_for_timeout(800)
            if tab_label == "Prospectivity":
                # Also trigger authenticated Cross-Section Drawer -> /gemini-interpret
                cs_btn = p1.locator("button:has-text('Cross-Section')").first
                if cs_btn.count() > 0:
                    cs_btn.click()
                    p1.wait_for_timeout(1200)
                    close_btn = p1.locator("button[aria-label='Close'], button:has-text('Close')").first
                    if close_btn.count() > 0:
                        close_btn.click()
                        p1.wait_for_timeout(200)
            cnt, bad = check_icons_and_dom(p1, subset_icons, f"admin-ws:{tab_label}")
            icon_failures.extend(bad)
            visited.append(f"admin-ws:{tab_label} (icons={cnt})")
        ctx1.close()

        # --- Role 2: SITE MANAGER (mine-selection + workspace/dongri-buzurg all 8 allowed tabs) ---
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 900})
        p2 = ctx2.new_page()
        p2.add_init_script(f"localStorage.setItem('moil_auth_token', '{sm_tok}');")
        attach_monitors(p2, "site_manager")

        p2.goto(f"{BASE_URL}/?route=mine-selection", wait_until="domcontentloaded", timeout=30000)
        p2.wait_for_timeout(800)
        cnt, bad = check_icons_and_dom(p2, subset_icons, "sm:mine-selection")
        icon_failures.extend(bad)
        visited.append(f"sm:mine-selection (icons={cnt})")

        p2.goto(f"{BASE_URL}/?route=workspace/dongri-buzurg", wait_until="domcontentloaded", timeout=30000)
        p2.wait_for_timeout(1200)
        ws_sm_tabs = [
            "Overview",
            "Site Intelligence & Pulse",
            "Prospectivity",
            "Production & Forecast",
            "Shortfall Diagnosis",
            "Corrective Actions",
            "Alerts",
            "What-If Simulator",
        ]
        for tab_label in ws_sm_tabs:
            btn = p2.locator(f"aside button:has-text('{tab_label}'), nav button:has-text('{tab_label}')").first
            btn.click()
            p2.wait_for_timeout(700)
            cnt, bad = check_icons_and_dom(p2, subset_icons, f"sm-ws:{tab_label}")
            icon_failures.extend(bad)
            visited.append(f"sm-ws:{tab_label} (icons={cnt})")
        ctx2.close()

        # --- Role 3: INDUSTRY VIEWER (industry-viewer all 5 tabs) ---
        ctx3 = browser.new_context(viewport={"width": 1440, "height": 900})
        p3 = ctx3.new_page()
        p3.add_init_script(f"localStorage.setItem('moil_auth_token', '{iv_tok}');")
        attach_monitors(p3, "industry_viewer")

        p3.goto(f"{BASE_URL}/?route=industry-viewer", wait_until="domcontentloaded", timeout=30000)
        p3.wait_for_timeout(1000)
        for tab_id in ("supply", "catalogue", "outlook", "esg", "compare"):
            p3.locator(f"#tab-{tab_id}").first.click()
            p3.wait_for_timeout(600)
            cnt, bad = check_icons_and_dom(p3, subset_icons, f"iv:{tab_id}")
            icon_failures.extend(bad)
            visited.append(f"iv:{tab_id} (icons={cnt})")
        ctx3.close()
        browser.close()

    print("\n" + "=" * 94)
    print(f"2. MULTI-ROLE SMOKE CRAWL ({len(visited)} views/tabs crawled across public, admin, site_manager, industry_viewer)")
    print("=" * 94)
    for v in visited:
        print(f"  OK  {v}")
    print("-" * 94)
    print(f"  Same-origin 4xx/5xx responses : {len(bad_responses)}")
    for b in bad_responses:
        print("   FAIL:", b)
    print(f"  Console errors                : {len(console_errors)}")
    for c in console_errors:
        print("   FAIL:", c)
    print(f"  Page errors                   : {len(page_errors)}")
    for pe in page_errors:
        print("   FAIL:", pe)
    print(f"  Material icon fallback issues : {len(icon_failures)}")
    for ic in icon_failures[:20]:
        print("   FAIL:", ic)
    print("=" * 94)
    assert not bad_responses, f"4xx/5xx errors detected: {bad_responses}"
    assert not console_errors, f"Console errors detected: {console_errors}"
    assert not page_errors, f"Page errors detected: {page_errors}"
    assert not icon_failures, f"Material symbol fallback text detected: {icon_failures}"


def grep_leftover_asset_names():
    replaced = [
        "dongri-buzurg-mine.png",
        "dongri-buzurg-night.png",
        "dongri-buzurg-night.jpg",
        "balaghat-mine.jpg",
        "beldongri-mine.jpg",
        "chikla-mine.jpg",
        "gumgaon-mine.jpg",
        "kandri-mine.jpg",
        "mansar-mine.jpg",
        "sitapatore-mine.jpg",
        "tirodi-mine.jpg",
        "ukwa-mine.jpg",
        "india-moil-map.png",
        "filter_bar_mining_bg.jpg",
        "mine_environment_landscape.jpg",
        "site_profile_mine_bg.jpg",
        "status_editorial_collage.jpg",
        "ff31-6f36-40d6-8de9-cbcd69e6527b.mp4",
    ]
    pat = re.compile("|".join(re.escape(x) for x in replaced))
    hits = []
    for base in ("frontend/src", "frontend/index.html", "backend/app"):
        if os.path.isfile(base):
            txt = open(base, "r", encoding="utf-8", errors="ignore").read()
            for m in pat.finditer(txt):
                hits.append((base, m.group(0)))
        elif os.path.isdir(base):
            for root, _, files in os.walk(base):
                for f in files:
                    if f.endswith((".ts", ".tsx", ".css", ".html", ".py")):
                        p = os.path.join(root, f)
                        txt = open(p, "r", encoding="utf-8", errors="ignore").read()
                        for m in pat.finditer(txt):
                            hits.append((p, m.group(0)))
    print("\n" + "=" * 94)
    print(f"3. LEFTOVER REPLACED PNG/JPG/MP4 REFERENCES IN CODE: {len(hits)}")
    for p, m in hits:
        print(f"  {p}: {m}")
    print("=" * 94)


def verify_api_contracts_and_report_ui(admin_tok: str, sm_tok: str, iv_tok: str):
    print("\n" + "=" * 94)
    print("4. HEALTH METADATA, RBAC API MATRIX (/model-predict, /gemini-interpret) & REPORT UI FLOW")
    print("=" * 94)

    # A. /api/v1/health exposes git_sha, build_time, and reports_available
    r_health = httpx.get(f"{BASE_URL}/api/v1/health", timeout=5.0)
    assert r_health.status_code == 200, f"/health returned {r_health.status_code}"
    hdata = r_health.json()
    assert hdata.get("status") == "ok" and hdata.get("models_loaded") and hdata.get("data_loaded"), hdata
    assert isinstance(hdata.get("reports_available"), bool), f"Missing bool reports_available: {hdata}"
    assert hdata.get("git_sha") and hdata["git_sha"] != "unknown", f"Missing git_sha: {hdata}"
    assert hdata.get("build_time") and hdata["build_time"] != "unbuilt", f"Missing build_time: {hdata}"
    reports_available = hdata["reports_available"]
    print(f"  OK  GET /api/v1/health -> reports_available={reports_available} git_sha={hdata['git_sha']} build_time={hdata['build_time']}")

    # Legacy non-UUID report ID must return 400
    r_legacy = httpx.get(
        f"{BASE_URL}/api/v1/reports/RPT-IND-2026-09-28-225642",
        headers={"Authorization": f"Bearer {admin_tok}"},
        timeout=5.0,
    )
    assert r_legacy.status_code == 400, f"Expected 400 on legacy non-UUID report_id, got {r_legacy.status_code}"
    print(f"  OK  GET /api/v1/reports/RPT-IND-2026-09-28-225642 -> {r_legacy.status_code} (strict UUID rejected)")

    # B. /model-predict and /gemini-interpret RBAC matrix (401 unauth, 200 admin/site_manager, 403 industry_viewer)
    predict_payload = {"latitude": 21.55, "longitude": 79.70}
    gemini_payload = {
        "latitude": 21.55,
        "longitude": 79.70,
        "site_name": "Dongri Buzurg Pit",
        "peak_grade_pct": 46.2,
        "seam_center_m": 45,
        "overburden_m": 18,
        "boreholes": [{"id": "BH-1", "dist": 120.0, "depth": 52.0, "dip": 34.0}],
    }
    cases = [
        ("/api/v1/prospectivity/model-predict", predict_payload),
        ("/api/v1/mines/model-predict", predict_payload),
        ("/api/v1/prospectivity/gemini-interpret", gemini_payload),
        ("/api/v1/mines/gemini-interpret", gemini_payload),
    ]
    role_expectations = [
        ("unauth", None, 401),
        ("admin", admin_tok, 200),
        ("site_manager", sm_tok, 200),
        ("industry_viewer", iv_tok, 403),
    ]
    for path, body in cases:
        statuses = {}
        for rname, tok, expected in role_expectations:
            headers = {"Authorization": f"Bearer {tok}"} if tok else {}
            resp = httpx.post(f"{BASE_URL}{path}", json=body, headers=headers, timeout=15.0)
            assert resp.status_code == expected, f"{path} for {rname}: expected {expected}, got {resp.status_code} ({resp.text[:200]})"
            statuses[rname] = resp.status_code
        print(f"  OK  POST {path:<40} -> {statuses}")

    # C. UI report buttons: disabled + tooltip when reports_available=false; API 503 verified directly
    if not reports_available:
        r_503 = httpx.post(
            f"{BASE_URL}/api/v1/reports/admin/overview?period_start=2026-09-01&period_end=2026-09-30",
            headers={"Authorization": f"Bearer {admin_tok}"},
            timeout=5.0,
        )
        assert r_503.status_code == 503, f"Expected 503 when PostgreSQL offline, got {r_503.status_code}"
        print(f"  OK  POST /api/v1/reports/admin/overview (DB offline) -> {r_503.status_code}")

    report_targets = [
        ("admin-cc", admin_tok, f"{BASE_URL}/?route=admin-control-center", "button:has-text('Reports & Dossiers')", "[data-testid='generate-report-btn']"),
        ("site_manager-ws", sm_tok, f"{BASE_URL}/?route=workspace/dongri-buzurg", None, "[data-testid='generate-report-btn']"),
        ("industry_viewer", iv_tok, f"{BASE_URL}/?route=industry-viewer", None, "[data-testid='generate-report-btn']"),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for label, tok, url, pre_click_sel, btn_sel in report_targets:
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            dialogs = []
            page_errs = []
            unexpected_console = []
            page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
            page.on("pageerror", lambda exc: page_errs.append(str(exc)))
            page.on("console", lambda m: (
                unexpected_console.append(m.text)
                if m.type == "error" and "503 (Service Unavailable)" not in m.text else None
            ))
            page.add_init_script(f"localStorage.setItem('moil_auth_token', '{tok}');")
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(800)
            if pre_click_sel:
                page.locator(pre_click_sel).first.click()
                page.wait_for_timeout(400)
            btn = page.locator(btn_sel).first
            btn.wait_for(state="visible", timeout=5000)
            if not reports_available:
                assert btn.is_disabled(), f"[{label}] Report button should be disabled when reports_available=false"
                tip = btn.get_attribute("title") or ""
                assert tip == "Reporting needs the database (offline in demo mode)", f"[{label}] Unexpected tooltip: {tip}"
                print(f"  OK  UI Report Button [{label:<15}] -> disabled=True | title='{tip}'")
            else:
                with page.expect_response(lambda r: "/api/v1/reports/" in r.url and r.request.method == "POST", timeout=15000) as resp_info:
                    btn.click()
                assert resp_info.value.status < 400
                print(f"  OK  UI Report Trigger [{label:<15}] -> HTTP {resp_info.value.status}")
            assert not dialogs, f"[{label}] Native alert/confirm opened unexpectedly: {dialogs}"
            assert not page_errs, f"[{label}] Page errors: {page_errs}"
            assert not unexpected_console, f"[{label}] Unexpected console errors: {unexpected_console}"
            ctx.close()
        browser.close()
    print("=" * 94)


if __name__ == "__main__":
    tok = login_token("admin", "admin123")
    sm_tok = login_token("sitemanager", "site123")
    iv_tok = login_token("industry", "industry123")
    measure_single_origin_cold_select(tok)
    icons = get_subset_icon_names()
    run_smoke_crawl(icons)
    grep_leftover_asset_names()
    verify_api_contracts_and_report_ui(tok, sm_tok, iv_tok)
