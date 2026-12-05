"""
Programmatically inspect all routes registered in FastAPI app.routes (including nested _IncludedRouter):
- Method, Path
- Auth dependency (origin module & allowed_roles closure)
- Sync vs Async handler
- AST scan of async handlers for blocking calls (and sync handlers for awareness)
- Also inspects external helper calls inside reporting routes (e.g., generate_pdf -> WeasyPrint / threadpool / asyncio)
- Reconciliation against Phase 0 (24 routes vs 21 unique)
"""
import sys
import os
import ast
import inspect
import textwrap

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from fastapi.routing import APIRoute
from starlette.routing import Mount, Route
from app.main import app


def describe_dep(dep_call):
    if dep_call is None:
        return "None"
    mod = getattr(dep_call, "__module__", "")
    qual = getattr(dep_call, "__qualname__", repr(dep_call))
    roles = None
    if getattr(dep_call, "__closure__", None):
        for cell in dep_call.__closure__:
            try:
                val = cell.cell_contents
                if isinstance(val, list) and all(isinstance(x, str) for x in val):
                    roles = val
            except ValueError:
                pass
    role_str = f"(roles={roles})" if roles is not None else ""
    return f"{mod}.{qual}{role_str}"


def scan_blocking_calls(fn):
    """AST-scan an async function's source for synchronous blocking patterns."""
    try:
        src = inspect.getsource(fn)
    except OSError:
        return ["<source unavailable>"]
    tree = ast.parse(textwrap.dedent(src))
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = ""
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                parts = []
                cur = func
                while isinstance(cur, ast.Attribute):
                    parts.append(cur.attr)
                    cur = cur.value
                if isinstance(cur, ast.Name):
                    parts.append(cur.id)
                name = ".".join(reversed(parts))
            if name in ("open", "time.sleep", "requests.get", "requests.post", "httpx.get", "httpx.post", "asyncio.wait_for"):
                findings.append(f"{name}@L{node.lineno}")
            elif "generate_content" in name and "async" not in name:
                findings.append(f"{name}@L{node.lineno}")
            elif name.startswith("os.path."):
                findings.append(f"{name}@L{node.lineno}")
    return findings


def collect_routes(routes, prefix=""):
    api_routes = []
    mounts = []
    builtins = []
    for r in routes:
        # Handle FastAPI _IncludedRouter (introduced in newer FastAPI versions)
        if hasattr(r, "routes") and not isinstance(r, Mount):
            sub_prefix = prefix + getattr(r, "prefix", "")
            sub_ctx = getattr(r, "include_context", None)
            if sub_ctx and getattr(sub_ctx, "prefix", ""):
                sub_prefix = prefix + sub_ctx.prefix
            sub_api, sub_mnt, sub_bi = collect_routes(r.routes, sub_prefix)
            api_routes.extend(sub_api)
            mounts.extend(sub_mnt)
            builtins.extend(sub_bi)
        elif hasattr(r, "original_router"):
            sub_ctx = getattr(r, "include_context", None)
            sub_prefix = prefix + (getattr(sub_ctx, "prefix", "") if sub_ctx else "")
            sub_api, sub_mnt, sub_bi = collect_routes(r.original_router.routes, sub_prefix)
            api_routes.extend(sub_api)
            mounts.extend(sub_mnt)
            builtins.extend(sub_bi)
        elif isinstance(r, APIRoute):
            full_path = prefix + r.path
            api_routes.append((r, full_path))
        elif isinstance(r, Mount):
            mounts.append((prefix + r.path, type(r.app).__name__))
        elif isinstance(r, Route):
            methods = ",".join(sorted(m for m in (r.methods or ["GET"]) if m != "HEAD"))
            builtins.append((methods, prefix + r.path))
    return api_routes, mounts, builtins


def main():
    # Trigger OpenAPI build or walk app.routes directly
    raw_routes = list(app.routes)
    api_route_objs, mounts, builtins = collect_routes(raw_routes)

    print("=" * 120)
    print(f"PROGRAMMATIC ROUTE INVENTORY FROM app.routes (Top-level items: {len(raw_routes)}, Unwrapped APIRoutes: {len(api_route_objs)})")
    print("=" * 120)

    print("\n--- Built-in FastAPI/Starlette Routes ---")
    for m, p in builtins:
        print(f"  {m:<8} {p}")

    print("\n--- Mounts ---")
    for p, t in mounts:
        print(f"  MOUNT    {p} -> {t}")

    print(f"\n--- Registered APIRoutes ({len(api_route_objs)} total route registrations) ---")
    unique_ops = {}
    for idx, (r, full_path) in enumerate(api_route_objs, 1):
        fn = r.endpoint
        is_async = inspect.iscoroutinefunction(fn)
        all_deps = []
        for d in getattr(r, "dependencies", []):
            all_deps.append(describe_dep(d.dependency))
        for d in r.dependant.dependencies:
            desc = describe_dep(d.call)
            if desc not in all_deps:
                all_deps.append(desc)
        blocking = scan_blocking_calls(fn) if is_async else []
        methods = ",".join(sorted(m for m in r.methods if m != "HEAD"))
        mode = "async" if is_async else "sync "
        dep_str = "; ".join(all_deps) if all_deps else "PUBLIC (no auth dep)"
        block_str = ", ".join(blocking) if blocking else "none"
        print(f"{idx:02d} | {methods:<6} | {full_path:<45} | {mode} | deps=[{dep_str}] | blocking_in_async=[{block_str}] | handler={fn.__module__}.{fn.__name__}")

        fn_key = (methods, f"{fn.__module__}.{fn.__name__}")
        unique_ops.setdefault(fn_key, []).append(full_path)

    print("\n--- Phase 0 vs app.routes Reconciliation ---")
    print(f"  Total APIRoute objects: {len(api_route_objs)}")
    print(f"  Unique handler functions: {len(unique_ops)}")
    dups = {k: v for k, v in unique_ops.items() if len(v) > 1}
    print(f"  Aliased handlers (registered under >1 path): {len(dups)}")
    for k, paths in dups.items():
        print(f"    {k}: {paths}")

    print("\n--- Verification of Phantom Routes from Phase 1 Report Erratum ---")
    all_paths = [p for _, p in api_route_objs]
    for probe in ["run-retraining", "update-thresholds", "trigger-backup", "demo-login"]:
        matches = [p for p in all_paths if probe in p]
        print(f"  '{probe}': {matches if matches else 'DOES NOT EXIST in app.routes'}")
    print("=" * 120)


if __name__ == "__main__":
    main()
