"""
Programmatic Route Guard Verification Test:
Enumerates every APIRoute inside app.routes and enforces:
1. Single consolidated require_role factory (app.api.v1.deps.require_role).
2. Every {mine_id}-scoped route MUST use app.api.v1.deps.require_role.
3. Every route without require_role MUST match the explicit PUBLIC_ROUTE_ALLOWLIST.
"""
from fastapi.routing import APIRoute
from starlette.routing import Mount

from app.main import app


def _unwrap_api_routes(routes, prefix=""):
    collected = []
    for r in routes:
        if hasattr(r, "routes") and not isinstance(r, Mount):
            sub_ctx = getattr(r, "include_context", None)
            sub_prefix = prefix + (getattr(sub_ctx, "prefix", "") if sub_ctx else getattr(r, "prefix", ""))
            collected.extend(_unwrap_api_routes(r.routes, sub_prefix))
        elif hasattr(r, "original_router"):
            sub_ctx = getattr(r, "include_context", None)
            sub_prefix = prefix + (getattr(sub_ctx, "prefix", "") if sub_ctx else "")
            collected.extend(_unwrap_api_routes(r.original_router.routes, sub_prefix))
        elif isinstance(r, APIRoute):
            collected.append((prefix + r.path, r))
    return collected


PUBLIC_ROUTE_ALLOWLIST = {
    ("POST", "/api/v1/auth/login"),
    ("GET", "/api/v1/auth/me"),
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/mines/model-predict"),
    ("POST", "/api/v1/prospectivity/model-predict"),
    ("GET", "/api/v1/weather"),
    ("GET", "/api/v1/weather/{mine_id}"),
    ("GET", "/api/v1/reports/download/{report_id}"),
    ("GET", "/api/v1/reports/{report_id}"),
}


def test_every_mine_route_uses_deps_require_role_and_public_matches_allowlist():
    api_routes = _unwrap_api_routes(app.routes)
    discovered_public = set()

    for full_path, r in api_routes:
        methods = tuple(sorted(m for m in r.methods if m != "HEAD"))
        assert len(methods) == 1
        method = methods[0]

        dep_calls = [d.dependency for d in getattr(r, "dependencies", [])]
        dep_calls.extend(d.call for d in r.dependant.dependencies)

        role_checkers = [
            fn for fn in dep_calls
            if fn is not None and getattr(fn, "__qualname__", "") == "require_role.<locals>.role_checker"
        ]

        # Enforce single consolidated require_role module
        for rc in role_checkers:
            assert rc.__module__ == "app.api.v1.deps", (
                f"Route {method} {full_path} used {rc.__module__} instead of consolidated app.api.v1.deps!"
            )

        if "{mine_id}" in full_path and not full_path.startswith("/api/v1/weather"):
            assert len(role_checkers) >= 1, f"Mine-scoped route {method} {full_path} is missing deps.require_role!"

        if not role_checkers:
            discovered_public.add((method, full_path))

    assert discovered_public == PUBLIC_ROUTE_ALLOWLIST, (
        f"Public routes mismatch!\nExtra: {discovered_public - PUBLIC_ROUTE_ALLOWLIST}\n"
        f"Missing: {PUBLIC_ROUTE_ALLOWLIST - discovered_public}"
    )
