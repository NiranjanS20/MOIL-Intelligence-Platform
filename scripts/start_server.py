"""
One-command single-origin production server launcher (MOIL Digital Mine Portal).
Builds frontend/dist with VITE_API_BASE_URL=/api/v1 if missing or --build is passed,
then starts FastAPI/Uvicorn bound to 127.0.0.1:8000 serving both API routes and SPA dist.
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(ROOT, "backend")
FRONTEND_DIR = os.path.join(ROOT, "frontend")
DIST_INDEX = os.path.join(FRONTEND_DIR, "dist", "index.html")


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

    if args.build or not os.path.exists(DIST_INDEX):
        build_frontend()

    cmd = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", args.host,
        "--port", str(args.port),
        "--no-access-log",
        "--log-level", "warning",
    ]
    print(f"[START] Serving single-origin MOIL app at http://{args.host}:{args.port} (API + frontend/dist)")
    raise SystemExit(subprocess.call(cmd, cwd=BACKEND_DIR))


if __name__ == "__main__":
    main()
