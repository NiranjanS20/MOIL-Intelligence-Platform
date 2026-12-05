"""Run 3 Lighthouse Mobile (4x CPU) passes against http://127.0.0.1:8000/ and report medians."""
import json
import os
import statistics
import subprocess
import sys


def run_three(tag: str, url: str = "http://127.0.0.1:8000/"):
    env = os.environ.copy()
    node_dir = r"C:\Program Files\nodejs"
    if os.path.isdir(node_dir) and node_dir not in env.get("PATH", ""):
        env["PATH"] = f"{node_dir};{env.get('PATH', '')}"

    runs = []
    for i in range(1, 4):
        out_path = os.path.abspath(f"reports/lh_ab_{tag}_{i}.json")
        cmd = (
            f'npx lighthouse {url} --output=json --output-path="{out_path}" '
            '--only-categories=performance --chrome-flags="--headless --no-sandbox"'
        )
        print(f"[{tag}] Running Lighthouse pass {i}/3 -> {out_path} ...", flush=True)
        subprocess.run(["cmd.exe", "/c", cmd], env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        d = json.load(open(out_path, "r", encoding="utf-8"))
        audits = d["audits"]
        perf = round((d["categories"]["performance"]["score"] or 0) * 100)
        row = {
            "score": perf,
            "fcp_ms": audits["first-contentful-paint"]["numericValue"],
            "lcp_ms": audits["largest-contentful-paint"]["numericValue"],
            "tbt_ms": audits["total-blocking-time"]["numericValue"],
            "si_ms": audits["speed-index"]["numericValue"],
            "tti_ms": audits["interactive"]["numericValue"],
            "bytes": audits["total-byte-weight"]["numericValue"],
        }
        runs.append(row)
        print(
            f"  Run {i}: Score={row['score']} | FCP={row['fcp_ms']:.0f}ms | LCP={row['lcp_ms']:.0f}ms | "
            f"TBT={row['tbt_ms']:.0f}ms | SI={row['si_ms']:.0f}ms | TTI={row['tti_ms']:.0f}ms | Bytes={row['bytes']:,.0f}",
            flush=True,
        )

    med = {k: statistics.median([r[k] for r in runs]) for k in runs[0]}
    print("-" * 88)
    print(
        f"[{tag}] MEDIAN (N=3): Score={med['score']:.0f}/100 | FCP={med['fcp_ms']/1000:.2f}s | "
        f"LCP={med['lcp_ms']/1000:.2f}s | TBT={med['tbt_ms']:.0f}ms | SI={med['si_ms']/1000:.2f}s | "
        f"TTI={med['tti_ms']/1000:.2f}s | Weight={med['bytes']/1024:.0f} KiB ({med['bytes']:,.0f} B)"
    )
    print("=" * 88)


if __name__ == "__main__":
    tag = sys.argv[1] if len(sys.argv) > 1 else "with_video"
    run_three(tag)
