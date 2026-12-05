import sys
import os
import inspect

sys.path.insert(0, os.path.abspath("backend"))

from app.main import app
from fastapi.routing import APIRoute
from starlette.routing import Mount

def get_all_routes(routes, prefix=""):
    result = []
    for r in routes:
        if isinstance(r, APIRoute):
            methods = sorted(list(r.methods))
            path = r.path
            name = r.name
            endpoint = r.endpoint
            endpoint_file = ""
            endpoint_line = 0
            if endpoint:
                try:
                    endpoint_file = inspect.getsourcefile(endpoint) or ""
                    endpoint_line = inspect.getsourcelines(endpoint)[1]
                except Exception:
                    pass
            deps = [str(d.dependency) for d in getattr(r, "dependencies", [])]
            result.append({
                "methods": methods,
                "path": path,
                "name": name,
                "file": f"{os.path.relpath(endpoint_file, os.path.abspath('.'))}:{endpoint_line}" if endpoint_file else "",
                "deps": deps,
                "response_model": str(getattr(r, "response_model", None))
            })
        elif isinstance(r, Mount):
            result.append({
                "methods": ["MOUNT"],
                "path": r.path,
                "name": r.name,
                "file": "StaticFiles" if "static" in r.name else str(r.app),
                "deps": [],
                "response_model": None
            })
        elif hasattr(r, "routes"):
            result.extend(get_all_routes(r.routes, prefix=prefix))
    return result

routes = get_all_routes(app.routes)
print(f"Total Routes found: {len(routes)}")
for r in routes:
    print(f"{r['methods']} {r['path']} -> {r['name']} ({r['file']}) | Deps: {r['deps']}")
