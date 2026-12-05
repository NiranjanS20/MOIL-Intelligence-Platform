"""Parse Vite rollup-plugin-visualizer dist/stats.json into library byte totals."""
import json
import os
import sys


def main():
    stats_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join("frontend", "dist", "stats.json")
    with open(stats_path, "r", encoding="utf-8") as f:
        d = json.load(f)

    parts = d.get("nodeParts", {})
    metas = d.get("nodeMetas", {})
    buckets = {}

    for uid, info in parts.items():
        id_str = metas.get(uid, {}).get("id", "")
        norm = id_str.replace("\\", "/")
        if "node_modules/" not in norm:
            pkg = "app-src"
        else:
            after = norm.split("node_modules/")[-1]
            segs = after.split("/")
            pkg = "/".join(segs[:2]) if segs[0].startswith("@") and len(segs) > 1 else segs[0]

        b = buckets.setdefault(pkg, {"rendered": 0, "gzip": 0, "modules": 0})
        b["rendered"] += info.get("renderedLength", 0)
        b["gzip"] += info.get("gzipLength", 0)
        b["modules"] += 1

    total_r = sum(v["rendered"] for v in buckets.values())
    total_g = sum(v["gzip"] for v in buckets.values())

    print("=" * 90)
    print(f"BUNDLE VISUALIZER BREAKDOWN ({stats_path})")
    print(f"Total Rendered: {total_r / 1024:,.1f} KB ({total_r:,} B) | Total Gzip: {total_g / 1024:,.1f} KB ({total_g:,} B)")
    print("=" * 90)
    print(f"{'Package / Source':<32} | {'Rendered KB':>11} | {'Share':>6} | {'Gzip KB':>9} | {'Modules':>7}")
    print("-" * 90)
    for k, v in sorted(buckets.items(), key=lambda x: -x[1]["rendered"])[:25]:
        rk = v["rendered"] / 1024
        gk = v["gzip"] / 1024
        pct = (v["rendered"] / total_r * 100) if total_r else 0
        print(f"{k:<32} | {rk:11.1f} | {pct:5.1f}% | {gk:9.1f} | {v['modules']:7d}")
    print("=" * 90)


if __name__ == "__main__":
    main()
