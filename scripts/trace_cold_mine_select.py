"""
Record a Chrome DevTools Performance Trace across 5 cold mine-select runs
(clicking 'Open Workspace' on Dongri Buzurg from /?route=mine-selection) on http://127.0.0.1:8000.
Reports medians across:
- Total wall time (click -> data + 2x rAF paint)
- Chunk download span (JS/CSS resource fetchStart -> responseEnd)
- JS parse/evaluate time (CDP Tracing v8.compile + EvaluateScript)
- API round-trip span (/api/v1/* fetchStart -> responseEnd)
- Render/layout/paint time (CDP Tracing Layout/UpdateLayoutTree/Paint/CompositeLayers + post-API paint)
"""
import json
import statistics
import time
import httpx
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:8000"


def login_token() -> str:
    r = httpx.post(f"{BASE_URL}/api/v1/auth/login", json={"username": "admin", "password": "admin123"}, timeout=5.0)
    r.raise_for_status()
    return r.json()["token"]


def union_span_ms(intervals: list[tuple[float, float]]) -> float:
    if not intervals:
        return 0.0
    sorted_iv = sorted(intervals)
    cur_s, cur_e = sorted_iv[0]
    total = 0.0
    for s, e in sorted_iv[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += max(0.0, cur_e - cur_s)
            cur_s, cur_e = s, e
    total += max(0.0, cur_e - cur_s)
    return total


def run_once(browser, token: str, run_idx: int):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    page.add_init_script(f"localStorage.setItem('moil_auth_token', '{token}');")

    page.goto(f"{BASE_URL}/?route=mine-selection", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(300)

    # Clear resource timing buffer right before click so we only inspect mine-select fetches
    page.evaluate("performance.clearResourceTimings()")

    trace_events = []
    trace_done = False

    def on_data(params):
        trace_events.extend(params.get("value", []))

    def on_complete(_params):
        nonlocal trace_done
        trace_done = True

    cdp.on("Tracing.dataCollected", on_data)
    cdp.on("Tracing.tracingComplete", on_complete)
    cdp.send("Tracing.start", {
        "categories": "devtools.timeline,v8.execute,blink.user_timing",
        "transferMode": "ReportEvents",
    })

    open_btn = page.locator("button:has-text('Open Workspace')").first
    t_mark_before = page.evaluate("performance.now()")
    with page.expect_response(lambda r: "/api/v1/mines/dongri-buzurg/corrective-action" in r.url and r.status == 200, timeout=20000):
        open_btn.click()
    # Wait for workspace UI & any secondary lazy chart chunks (e.g. echarts) + paint
    page.locator("text=ENVIRONMENTAL CONDITIONS").first.wait_for(timeout=15000)

    total_wall_ms = page.evaluate(f"""() => new Promise(resolve => {{
        requestAnimationFrame(() => requestAnimationFrame(() => resolve(performance.now() - {t_mark_before})));
    }})""")
    page.wait_for_timeout(150)

    cdp.send("Tracing.end")
    t_wait = time.perf_counter()
    while not trace_done and (time.perf_counter() - t_wait) < 10.0:
        page.wait_for_timeout(50)

    resources = page.evaluate("""() => performance.getEntriesByType('resource').map(e => ({
        name: e.name,
        initiatorType: e.initiatorType,
        startTime: e.startTime,
        fetchStart: e.fetchStart,
        responseEnd: e.responseEnd,
        duration: e.duration,
        transferSize: e.transferSize || 0,
    }))""")

    # Group ResourceTiming intervals
    chunk_ivs = []
    chunk_bytes = 0
    chunk_names = []
    api_ivs = []
    for res in resources:
        url = res["name"]
        if "/api/v1/" in url:
            api_ivs.append((res["startTime"], res["responseEnd"]))
        elif "/assets/" in url and (".js" in url or ".css" in url):
            chunk_ivs.append((res["startTime"], res["responseEnd"]))
            chunk_bytes += res["transferSize"]
            chunk_names.append((url.split("/")[-1], round(res["duration"], 1), res["transferSize"]))

    chunk_span_ms = union_span_ms(chunk_ivs)
    api_span_ms = union_span_ms(api_ivs)

    # Parse Chrome Tracing complete ('X') events for main-thread CPU time breakdown
    import collections
    parse_eval_us = 0.0
    render_us = 0.0
    by_name = collections.Counter()
    main_pids_tids = set()
    for ev in trace_events:
        if ev.get("ph") == "M" and ev.get("name") == "thread_name":
            tname = (ev.get("args") or {}).get("name", "")
            if tname == "CrRendererMain":
                main_pids_tids.add((ev.get("pid"), ev.get("tid")))

    for ev in trace_events:
        if main_pids_tids and (ev.get("pid"), ev.get("tid")) not in main_pids_tids:
            continue
        if ev.get("ph") != "X":
            continue
        name = ev.get("name", "")
        dur = float(ev.get("dur", 0.0))
        by_name[name] += dur / 1000.0
        if name in ("v8.compile", "v8.compileModule", "EvaluateScript", "v8.evaluateModule", "V8.CompileCode", "v8.parseOnBackground"):
            parse_eval_us += dur
        elif name in ("UpdateLayoutTree", "Layout", "Paint", "CompositeLayers", "PrePaint", "Commit"):
            render_us += dur

    if run_idx == 1:
        print("  [Run 1 Chunks Downloaded]:", chunk_names)
        print("  [Run 1 Top Main-Thread Trace Events]:", [(k, round(v, 1)) for k, v in by_name.most_common(12)])

    ctx.close()
    row = {
        "total_wall_ms": total_wall_ms,
        "chunk_download_ms": chunk_span_ms,
        "chunk_bytes": chunk_bytes,
        "chunk_count": len(chunk_ivs),
        "parse_eval_ms": parse_eval_us / 1000.0,
        "api_ms": api_span_ms,
        "render_ms": render_us / 1000.0,
    }
    print(
        f"  Run {run_idx}: total={row['total_wall_ms']:6.1f}ms | chunks={row['chunk_download_ms']:5.1f}ms ({row['chunk_count']} files, {row['chunk_bytes']:,}B) | "
        f"parse/eval={row['parse_eval_ms']:5.1f}ms | API={row['api_ms']:5.1f}ms | render={row['render_ms']:5.1f}ms",
        flush=True,
    )
    return row


def main():
    tok = login_token()
    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for i in range(1, 6):
            rows.append(run_once(browser, tok, i))
        browser.close()

    med = {k: statistics.median(r[k] for r in rows) for k in rows[0]}
    print("-" * 96)
    print(
        f"MEDIAN (N=5, Chrome CDP Trace on http://127.0.0.1:8000): "
        f"total={med['total_wall_ms']:.1f}ms | chunks={med['chunk_download_ms']:.1f}ms ({med['chunk_bytes']:,.0f}B) | "
        f"parse/eval={med['parse_eval_ms']:.1f}ms | API={med['api_ms']:.1f}ms | render={med['render_ms']:.1f}ms"
    )
    dom = max(
        ("chunk_download", med["chunk_download_ms"]),
        ("parse_eval", med["parse_eval_ms"]),
        ("api", med["api_ms"]),
        ("render", med["render_ms"]),
        key=lambda x: x[1],
    )
    print(f"DOMINANT STAGE BY MEDIAN SPAN/CPU: {dom[0]} ({dom[1]:.1f}ms)")
    print("=" * 96)


if __name__ == "__main__":
    main()
