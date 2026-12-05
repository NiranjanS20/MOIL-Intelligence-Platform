import sys
import os
import time
import gzip
import json
import statistics

sys.path.insert(0, os.path.abspath("backend"))

from app.core.config import settings
from app.services.model_registry import model_registry
from app.services.data_registry import data_registry
from app.services.workspace_service import precompute_workspace_data, get_workspace
from app.schemas.responses import Envelope, ResponseMeta, MineWorkspaceData
import orjson

print("Initializing registries...")
model_registry.load_models()
data_registry.load_data()
precompute_workspace_data()

print("\n" + "=" * 80)
print("STAGE-BY-STAGE TIME BREAKDOWN FOR /mines/{mine_id}/workspace")
print("=" * 80)

mine_id = "dongri-buzurg"

# 1. Dict lookup
times_lookup = []
for _ in range(1000):
    t0 = time.perf_counter()
    ws = get_workspace(mine_id)
    times_lookup.append((time.perf_counter() - t0) * 1000)

# 2. Pydantic model_dump / Envelope construction
times_pydantic = []
for _ in range(1000):
    t0 = time.perf_counter()
    meta = ResponseMeta(model_version="v2.1.0-xgb", computed_at="2026-11-20T12:00:00Z")
    env = Envelope(success=True, data=ws, meta=meta)
    dumped = env.model_dump()
    times_pydantic.append((time.perf_counter() - t0) * 1000)

# 3. JSON serialization with stdlib json
times_json_stdlib = []
for _ in range(1000):
    t0 = time.perf_counter()
    s = json.dumps(dumped)
    times_json_stdlib.append((time.perf_counter() - t0) * 1000)

raw_bytes = s.encode('utf-8')

# 4. JSON serialization with orjson
times_json_orjson = []
for _ in range(1000):
    t0 = time.perf_counter()
    b = orjson.dumps(dumped, option=orjson.OPT_SORT_KEYS)
    times_json_orjson.append((time.perf_counter() - t0) * 1000)

# 5. Gzip compression (level 6)
times_gzip = []
for _ in range(1000):
    t0 = time.perf_counter()
    gz = gzip.compress(raw_bytes, compresslevel=6)
    times_gzip.append((time.perf_counter() - t0) * 1000)

print(f"Raw payload size: {len(raw_bytes):,} bytes ({len(raw_bytes)/1024:.2f} KB)")
print(f"Gzipped payload size: {len(gz):,} bytes ({len(gz)/1024:.2f} KB) - compression ratio: {len(raw_bytes)/len(gz):.2f}x")
print()
print(f"1. In-memory dict lookup:        mean={statistics.mean(times_lookup):.4f} ms, p50={statistics.median(times_lookup):.4f} ms, p95={sorted(times_lookup)[950]:.4f} ms")
print(f"2. Pydantic validation/dump:     mean={statistics.mean(times_pydantic):.4f} ms, p50={statistics.median(times_pydantic):.4f} ms, p95={sorted(times_pydantic)[950]:.4f} ms")
print(f"3. Stdlib json.dumps():          mean={statistics.mean(times_json_stdlib):.4f} ms, p50={statistics.median(times_json_stdlib):.4f} ms, p95={sorted(times_json_stdlib)[950]:.4f} ms")
print(f"4. orjson.dumps():               mean={statistics.mean(times_json_orjson):.4f} ms, p50={statistics.median(times_json_orjson):.4f} ms, p95={sorted(times_json_orjson)[950]:.4f} ms")
print(f"5. Gzip compression (lvl 6):     mean={statistics.mean(times_gzip):.4f} ms, p50={statistics.median(times_gzip):.4f} ms, p95={sorted(times_gzip)[950]:.4f} ms")
print("-" * 80)
total_dynamic = statistics.mean(times_lookup) + statistics.mean(times_pydantic) + statistics.mean(times_json_stdlib) + statistics.mean(times_gzip)
print(f"Total dynamic per-request cost: {total_dynamic:.4f} ms (dominated by Pydantic validation: {statistics.mean(times_pydantic)/total_dynamic*100:.1f}%)")

