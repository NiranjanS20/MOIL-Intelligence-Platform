from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, model_validator
from typing import Optional, Any, Tuple
from cachetools import LRUCache
from app.schemas.responses import Envelope, ResponseMeta
from app.services.whatif_service import simulate_whatif, get_whatif_bounds
from app.api.v1.deps import require_role
from fastapi.concurrency import run_in_threadpool
import datetime
import time

router = APIRouter()

# Bounded LRU cache for deterministic What-If simulations with explicit canonical tuple keys
_whatif_lru: LRUCache = LRUCache(maxsize=512)


def round_to_step(value: float, step: float) -> float:
    """Round continuous slider inputs cleanly to the UI slider step before key & inference."""
    return round(round(float(value) / step) * step, 4)


class WhatIfRequest(BaseModel):
    equipment_uptime_pct: float = 85.0
    plant_availability_pct: float = 80.0
    blasting_delay_days: float = 2.0
    rainfall_mm: float = 50.0
    target_tons_per_day_override: Optional[float] = None

    @model_validator(mode="before")
    @classmethod
    def handle_legacy_fields(cls, data: Any):
        if isinstance(data, dict):
            if "equipment_uptime_pct" not in data and "equipment_availability_pct" in data:
                data["equipment_uptime_pct"] = data["equipment_availability_pct"]
            if "rainfall_mm" not in data and "precipitation_mm" in data:
                data["rainfall_mm"] = data["precipitation_mm"]
        return data


def normalize_whatif_inputs(req: WhatIfRequest) -> Tuple[float, float, float, float, Optional[float]]:
    """Quantize What-If inputs to the exact UI slider steps before caching and inference."""
    eq = round_to_step(req.equipment_uptime_pct, 0.5)
    pl = round_to_step(req.plant_availability_pct, 0.5)
    bl = round_to_step(req.blasting_delay_days, 1.0)
    ra = round_to_step(req.rainfall_mm, 0.5)
    tgt = round_to_step(req.target_tons_per_day_override, 1.0) if req.target_tons_per_day_override is not None else None
    return eq, pl, bl, ra, tgt


def build_whatif_key(mine_id: str, norm_inputs: Tuple[float, float, float, float, Optional[float]]) -> Tuple:
    """Explicit canonical cache key built from step-rounded values."""
    return (mine_id.lower().strip(), *norm_inputs)


@router.get("/{mine_id}/bounds", response_model=Envelope[dict], dependencies=[Depends(require_role(["admin", "site_manager"]))])
async def get_bounds(mine_id: str):
    """Returns the cached per-mine slider configuration based on training data ranges."""
    try:
        bounds = get_whatif_bounds(mine_id)
        return Envelope(
            success=True,
            data=bounds,
            meta=ResponseMeta(model_version="v2", computed_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        if "No model" in str(e) or "missing" in str(e).lower() or "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{mine_id}/simulate", response_model=Envelope[dict], dependencies=[Depends(require_role(["admin", "site_manager"]))])
async def run_simulation(mine_id: str, req: WhatIfRequest):
    """Live XGBoost inference for What-If Simulator with step-rounded inputs & bounded LRU cache."""
    try:
        start_time = time.perf_counter()
        eq, pl, bl, ra, tgt = normalize_whatif_inputs(req)
        cache_key = build_whatif_key(mine_id, (eq, pl, bl, ra, tgt))

        cached = _whatif_lru.get(cache_key)
        if cached is not None:
            payload = dict(cached)
            payload["cache_hit"] = True
            payload["inference_time_ms"] = round((time.perf_counter() - start_time) * 1000, 3)
            return Envelope(
                success=True,
                data=payload,
                meta=ResponseMeta(model_version=payload.get("model_version", "v2"), computed_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
            )

        bounds = get_whatif_bounds(mine_id)
        result = await run_in_threadpool(
            simulate_whatif,
            mine_id,
            eq,
            pl,
            bl,
            ra,
            bounds,
            tgt
        )
        _whatif_lru[cache_key] = dict(result)

        response_payload = dict(result)
        response_payload["cache_hit"] = False
        response_payload["inference_time_ms"] = round((time.perf_counter() - start_time) * 1000, 3)
        return Envelope(
            success=True,
            data=response_payload,
            meta=ResponseMeta(model_version=response_payload.get("model_version", "v2"), computed_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
        )
    except Exception as e:
        if "No model" in str(e) or "missing" in str(e).lower() or "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=str(e))
