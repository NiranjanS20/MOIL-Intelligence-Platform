"""
Record a Chrome DevTools Performance Trace across 5 cold mine-select runs
(clicking 'Open Workspace' on Dongri Buzurg from /?route=mine-selection) on http://127.0.0.1:8000.
CPU throttle: 1x (unthrottled, explicit CDP Emulation.setCPUThrottlingRate rate=1).
Reports medians across:
- Total wall time (click -> data + 2x rAF paint)
- Disjoint main-thread stage partition summing to 100% of total wall time:
  scripting_ms + rendering_ms + painting_ms + idle_ms == total_wall_ms
- Network ResourceTiming spans (chunk download span & API round-trip span)
"""
import collections
import statistics
import time
import httpx
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:8000"

PAINTING_EVENTS = {
    "Paint",
    "PaintImage",
    "CompositeLayers",
    "Commit",
    "UpdateLayerTree",
    "Layerize",
    "RasterTask",
    "Decode Image",
    "GPUTask",
}
RENDERING_EVENTS = {
    "UpdateLayoutTree",
    "RecalculateStyles",
    "Layout",
    "PrePaint",
    "HitTest",
    "ScheduleStyleRecalculation",
    "Animation",
}
SCRIPTING_EVENTS = {
    "v8.compile",
    "v8.compileModule",
    "EvaluateScript",
    "v8.evaluateModule",
    "V8.CompileCode",
    "v8.parseOnBackground",
    "v8.callFunction",
    "FunctionCall",
    "EventDispatch",
    "FireAnimationFrame",
    "TimerFire",
    "RunMicrotasks",
    "Microtask",
    "XHRReadyStateChange",
    "XHRLoad",
    "MajorGC",
    "MinorGC",
    "V8.GCScavenger",
    "V8.GCMarkCompact",
    "ParseHTML",
    "ResourceSendRequest",
    "ResourceReceiveResponse",
    "ResourceFinish",
    "RunTask",
    "ThreadControllerImpl::RunTask",
}


def classify_event(name: str) -> str | None:
    if name in PAINTING_EVENTS:
        return "painting"
    if name in RENDERING_EVENTS:
        return "rendering"
    if name in SCRIPTING_EVENTS or name.startswith("v8.") or name.startswith("V8."):
        return "scripting"
    return None


def partition_main_thread_ms(
    events: list[tuple[float, float, int, str]],
    window_start_us: float,
    window_end_us: float,
) -> dict[str, float]:
    """
    Sweep-line partition of [window_start_us, window_end_us] so every atomic interval
    gets assigned to its innermost (smallest enclosing dur) classified event.
    Guarantees scripting + rendering + painting + idle == total_window_ms.
    """
    pts = {window_start_us, window_end_us}
    clipped = []
    for s, e, eid, cat in events:
        cs = max(s, window_start_us)
        ce = min(e, window_end_us)
        if ce > cs:
            clipped.append((cs, ce, e - s, eid, cat))
            pts.add(cs)
            pts.add(ce)

    coords = sorted(pts)
    totals_us = {"scripting": 0.0, "rendering": 0.0, "painting": 0.0, "idle": 0.0}
    # Priority when durations tie: painting > rendering > scripting
    cat_rank = {"painting": 3, "rendering": 2, "scripting": 1}

    for i in range(len(coords) - 1):
        a, b = coords[i], coords[i + 1]
        dt = b - a
        if dt <= 0:
            continue
        mid = (a + b) * 0.5
        best_key = None
        best_cat = "idle"
        for cs, ce, orig_dur, eid, cat in clipped:
            if cs <= mid <= ce:
                # Innermost = smallest orig_dur; tie-break by category specificity
                key = (orig_dur, -cat_rank.get(cat, 0), -eid)
                if best_key is None or key < best_key:
                    best_key = key
                    best_cat = cat
        totals_us[best_cat] += dt

    return {k: v / 1000.0 for k, v in totals_us.items()}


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
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
    page.add_init_script(f"localStorage.setItem('moil_auth_token', '{token}');")

    page.goto(f"{BASE_URL}/?route=mine-selection", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(300)

    # Clear resource timing buffer right before click so we only inspect mine-select fetches
    page.evaluate("performance.clearResourceTimings(); performance.clearMarks();")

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
    t_mark_before = page.evaluate("() => { performance.mark('cold-select-start'); return performance.now(); }")
    with page.expect_response(lambda r: "/api/v1/mines/dongri-buzurg/corrective-action" in r.url and r.status == 200, timeout=20000):
        open_btn.click()
    # Wait for workspace UI & any secondary lazy chart chunks (e.g. echarts) + paint
    page.locator("text=ENVIRONMENTAL CONDITIONS").first.wait_for(timeout=15000)

    total_wall_ms = page.evaluate(f"""() => new Promise(resolve => {{
        requestAnimationFrame(() => requestAnimationFrame(() => {{
            performance.mark('cold-select-end');
            resolve(performance.now() - {t_mark_before});
        }}));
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

    # Identify CrRendererMain pid/tid and cold-select-start / cold-select-end trace timestamps
    by_name = collections.Counter()
    main_pids_tids = set()
    mark_start_us = None
    mark_end_us = None
    for ev in trace_events:
        if ev.get("ph") == "M" and ev.get("name") == "thread_name":
            tname = (ev.get("args") or {}).get("name", "")
            if tname == "CrRendererMain":
                main_pids_tids.add((ev.get("pid"), ev.get("tid")))
        ename = ev.get("name", "")
        if ename == "cold-select-start" and mark_start_us is None:
            mark_start_us = float(ev.get("ts", 0.0))
        elif ename == "cold-select-end":
            mark_end_us = float(ev.get("ts", 0.0))

    if mark_start_us is None or mark_end_us is None or mark_end_us <= mark_start_us:
        raise RuntimeError(f"Could not locate user timing marks in trace: start={mark_start_us}, end={mark_end_us}")

    window_wall_ms = (mark_end_us - mark_start_us) / 1000.0
    classified_events = []
    for idx, ev in enumerate(trace_events):
        if main_pids_tids and (ev.get("pid"), ev.get("tid")) not in main_pids_tids:
            continue
        if ev.get("ph") != "X":
            continue
        name = ev.get("name", "")
        s = float(ev.get("ts", 0.0))
        dur = float(ev.get("dur", 0.0))
        e = s + dur
        if e <= mark_start_us or s >= mark_end_us or dur <= 0:
            continue
        by_name[name] += (min(e, mark_end_us) - max(s, mark_start_us)) / 1000.0
        cat = classify_event(name)
        if cat:
            classified_events.append((s, e, idx, cat))

    parts = partition_main_thread_ms(classified_events, mark_start_us, mark_end_us)

    if run_idx == 1:
        print("  [Run 1 Chunks Downloaded]:", chunk_names)
        print("  [Run 1 Top Window Main-Thread Events (ms inclusive)]:", [(k, round(v, 1)) for k, v in by_name.most_common(12)])

    ctx.close()
    row = {
        "total_wall_ms": window_wall_ms,
        "perf_now_ms": total_wall_ms,
        "scripting_ms": parts["scripting"],
        "rendering_ms": parts["rendering"],
        "painting_ms": parts["painting"],
        "idle_ms": parts["idle"],
        "chunk_download_ms": chunk_span_ms,
        "chunk_bytes": chunk_bytes,
        "chunk_count": len(chunk_ivs),
        "api_ms": api_span_ms,
    }
    stage_sum = row["scripting_ms"] + row["rendering_ms"] + row["painting_ms"] + row["idle_ms"]
    print(
        f"  Run {run_idx}: wall={row['total_wall_ms']:6.1f}ms (sum={stage_sum:6.1f}ms) | "
        f"scripting={row['scripting_ms']:5.1f}ms | rendering={row['rendering_ms']:5.1f}ms | "
        f"painting={row['painting_ms']:5.1f}ms | idle={row['idle_ms']:5.1f}ms || "
        f"net: chunks={row['chunk_download_ms']:5.1f}ms ({row['chunk_count']}f, {row['chunk_bytes']:,}B), API={row['api_ms']:5.1f}ms",
        flush=True,
    )
    return row


def main():
    tok = login_token()
    rows = []
    print("=" * 108)
    print("COLD MINE SELECT CDP PERFORMANCE TRACE (CPU throttle: 1x unthrottled | Disjoint Main-Thread Partition)")
    print("=" * 108)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for i in range(1, 6):
            rows.append(run_once(browser, tok, i))
        browser.close()

    med = {k: statistics.median(r[k] for r in rows) for k in rows[0]}
    med_sum = med["scripting_ms"] + med["rendering_ms"] + med["painting_ms"] + med["idle_ms"]
    print("-" * 108)
    print(
        f"MEDIAN (N=5, CPU=1x unthrottled): wall={med['total_wall_ms']:.1f}ms (partition_sum={med_sum:.1f}ms) | "
        f"scripting={med['scripting_ms']:.1f}ms ({100*med['scripting_ms']/med_sum:.1f}%) | "
        f"rendering={med['rendering_ms']:.1f}ms ({100*med['rendering_ms']/med_sum:.1f}%) | "
        f"painting={med['painting_ms']:.1f}ms ({100*med['painting_ms']/med_sum:.1f}%) | "
        f"idle={med['idle_ms']:.1f}ms ({100*med['idle_ms']/med_sum:.1f}%)"
    )
    print(
        f"NETWORK SPANS (overlapped/concurrent with main thread): "
        f"chunks={med['chunk_download_ms']:.1f}ms ({med['chunk_bytes']:,.0f}B) | API={med['api_ms']:.1f}ms"
    )
    print("=" * 108)


if __name__ == "__main__":
    main()
