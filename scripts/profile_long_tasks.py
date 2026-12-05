"""Profile Long Tasks & Mainthread Work Breakdown from Lighthouse JSON."""
import json
import sys


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "reports/lighthouse_after.json"
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    audits = d.get("audits", {})

    print("=" * 80)
    print(f"LONG TASKS & MAINTHREAD PROFILE: {path}")
    print("=" * 80)
    mt = audits.get("mainthread-work-breakdown", {}).get("details", {}).get("items", [])
    print("\n--- Main-Thread Work Breakdown ---")
    for x in mt:
        print(f"  {str(x.get('groupLabel', '')):<32} | {x.get('duration', 0):8.1f} ms")

    lt = audits.get("long-tasks", {}).get("details", {}).get("items", [])
    print(f"\n--- Long Tasks ({len(lt)} total) ---")
    for x in lt[:15]:
        print(f"  start={x.get('startTime', 0):7.1f}ms | dur={x.get('duration', 0):7.1f}ms | url={x.get('url', '')}")

    diag = [
        "render-blocking-resources",
        "uses-rel-preconnect",
        "font-display",
        "largest-contentful-paint-element",
        "uses-optimized-images",
        "modern-image-formats",
        "offscreen-images",
        "unsized-images",
    ]
    print("\n--- Asset & Render Diagnostics ---")
    for k in diag:
        a = audits.get(k, {})
        print(f"  {k:<32} | score={a.get('score')} | {a.get('displayValue', '')}")
        items = a.get("details", {}).get("items", [])
        for it in items[:5]:
            url = it.get("url") or (it.get("node", {}) or {}).get("snippet", "")
            wasted = it.get("wastedBytes", "")
            print(f"    -> {url[:80]} | wastedBytes={wasted}")
    print("=" * 80)


if __name__ == "__main__":
    main()
