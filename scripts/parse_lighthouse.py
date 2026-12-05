"""Parse Lighthouse JSON report into concise performance summary + network requests."""
import json
import sys


def main():
    path = sys.argv[1]
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    cats = d.get("categories", {})
    audits = d.get("audits", {})
    score = cats.get("performance", {}).get("score")
    print("=" * 80)
    print(f"LIGHTHOUSE REPORT: {path}")
    print(f"Performance Score: {int(score * 100) if score is not None else 'N/A'} / 100")
    print(f"CPU Slowdown Multiplier: {d.get('configSettings', {}).get('throttling', {}).get('cpuSlowdownMultiplier')}")
    print("-" * 80)
    keys = [
        "first-contentful-paint",
        "largest-contentful-paint",
        "total-blocking-time",
        "speed-index",
        "interactive",
        "cumulative-layout-shift",
        "bootup-time",
        "mainthread-work-breakdown",
        "total-byte-weight",
        "unused-javascript",
    ]
    for k in keys:
        a = audits.get(k, {})
        print(f"{k:<30} | {str(a.get('displayValue', '')):<22} | numeric={a.get('numericValue', 0):.1f}")

    boot = audits.get("bootup-time", {}).get("details", {}).get("items", [])
    if boot:
        print("\nTop Script Bootup / Parse Times:")
        for item in boot[:6]:
            print(f"  {item.get('total', 0):8.1f} ms | scriptParse={item.get('scriptParseCompile', 0):6.1f} ms | scripting={item.get('scripting', 0):7.1f} ms | {item.get('url')}")

    reqs = audits.get("network-requests", {}).get("details", {}).get("items", [])
    if reqs:
        print(f"\nNetwork Requests ({len(reqs)} total, sorted by transferSize):")
        for x in sorted(reqs, key=lambda i: -i.get("transferSize", 0))[:20]:
            print(f"  {x.get('transferSize', 0):>10,} B | res={x.get('resourceSize', 0):>10,} B | {x.get('statusCode')} | {str(x.get('resourceType', '')):<10} | {x.get('url')}")
    print("=" * 80)


if __name__ == "__main__":
    main()
