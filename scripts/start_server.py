"""
One-command single-origin production server launcher (MOIL Digital Mine Portal).
- Explicitly sets ENV=local for local launcher sessions unless already overridden.
- Rebuilds frontend/dist with VITE_API_BASE_URL=/api/v1 whenever any source/config
  file under frontend/src, frontend/index.html, frontend/package.json, or
  frontend/vite.config.ts is newer than frontend/dist/index.html (or if missing).
- Logs git_sha and build_time on startup and binds to 127.0.0.1:8000 by default.
"""
import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(ROOT, "backend")
FRONTEND_DIR = os.path.join(ROOT, "frontend")
DIST_INDEX = os.path.join(FRONTEND_DIR, "dist", "index.html")


def needs_frontend_rebuild() -> tuple[bool, str]:
    if not os.path.exists(DIST_INDEX):
        return True, "dist/index.html missing"
    dist_mtime = os.path.getmtime(DIST_INDEX)

    watch_files = [
        os.path.join(FRONTEND_DIR, "index.html"),
        os.path.join(FRONTEND_DIR, "package.json"),
        os.path.join(FRONTEND_DIR, "vite.config.ts"),
    ]
    for wf in watch_files:
        if os.path.exists(wf) and os.path.getmtime(wf) > dist_mtime:
            return True, f"{os.path.basename(wf)} newer than dist/index.html"

    src_dir = os.path.join(FRONTEND_DIR, "src")
    for root, _, files in os.walk(src_dir):
        for f in files:
            fp = os.path.join(root, f)
            if os.path.getmtime(fp) > dist_mtime:
                rel = os.path.relpath(fp, FRONTEND_DIR)
                return True, f"{rel} newer than dist/index.html"
    return False, "dist is up-to-date"


def get_git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        ).strip() or "unknown"
    except Exception:
        return "unknown"


def get_build_time() -> str:
    if os.path.isfile(DIST_INDEX):
        return datetime.fromtimestamp(os.path.getmtime(DIST_INDEX), tz=timezone.utc).isoformat()
    return "unbuilt"


def build_frontend() -> None:
    env = os.environ.copy()
    env["VITE_API_BASE_URL"] = "/api/v1"
    node_dir = r"C:\Program Files\nodejs"
    if os.path.isdir(node_dir) and node_dir not in env.get("PATH", ""):
        env["PATH"] = f"{node_dir};{env.get('PATH', '')}"
    print("[START] Building frontend/dist with VITE_API_BASE_URL=/api/v1 ...")
    subprocess.run(["cmd.exe", "/c", "npm run build"], cwd=FRONTEND_DIR, env=env, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start single-origin MOIL portal on 127.0.0.1")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--build", action="store_true", help="Force rebuild of frontend/dist before serving")
    args = parser.parse_args()

    os.environ.setdefault("ENV", "local")
    should_build, reason = needs_frontend_rebuild()
    if args.build:
        build_frontend()
    elif should_build:
        print(f"[START] Rebuilding frontend ({reason})...")
        build_frontend()
    else:
        print(f"[START] Frontend skipped build ({reason}).")

    git_sha = get_git_sha()
    build_time = get_build_time()
    os.environ["GIT_SHA"] = git_sha
    os.environ["BUILD_TIME"] = build_time
    print(f"[START] git_sha={git_sha} | build_time={build_time} | ENV={os.environ['ENV']}")
    print(f"[START] Serving single-origin MOIL app at http://{args.host}:{args.port} (API + frontend/dist)")

    cmd = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", args.host,
        "--port", str(args.port),
        "--no-access-log",
        "--log-level", "warning",
    ]
    raise SystemExit(subprocess.call(cmd, cwd=BACKEND_DIR, env=os.environ.copy()))


if __name__ == "__main__":
    main()
