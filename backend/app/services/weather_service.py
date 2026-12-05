"""
Backend-Only Weather Service with Last-Known-Good (LKG) Resilience.
- Uses async-native httpx.AsyncClient with explicit timeout=3.0s (no OS threads, no zombie threads).
- Maintains in-memory fresh cache (TTL 300s) + separate Last-Known-Good (LKG) store.
- Keeps OPENWEATHER_API_KEY exclusively on the server (never exposed to browser bundle).
- Gracefully degrades to LKG or calibrated baseline when WEATHER_ENABLED=False,
  no API key is set, or upstream OpenWeatherMap fails/times out.
"""

import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
from app.core.config import settings

LAT = 21.49
LON = 79.66
FRESH_TTL_SECONDS = 300.0

# Separate LKG and freshness timestamp stores keyed by canonical mine slug
_lkg_store: Dict[str, Dict[str, Any]] = {}
_fresh_until: Dict[str, float] = {}


def _baseline_weather(mine_name: str) -> Dict[str, Any]:
    return {
        "temp": 31.4,
        "feelsLike": 34.2,
        "humidity": 68,
        "rainfallMm": 4.2,
        "weatherCondition": "Partly Cloudy",
        "weatherIcon": "02d",
        "windSpeedKmh": 14.5,
        "city": f"{mine_name} Station",
        "isLive": False,
        "stale": True,
        "source": "MOIL Station Baseline (Offline)",
        "lastUpdated": "Fallback Baseline (Offline)",
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


def seed_lkg_weather(mine_id: str, payload: Dict[str, Any]) -> None:
    """Helper to seed LKG cache (e.g. from background task or tests)."""
    key = mine_id.lower().strip()
    _lkg_store[key] = dict(payload)
    _fresh_until[key] = time.monotonic() + FRESH_TTL_SECONDS


def clear_weather_cache() -> None:
    _lkg_store.clear()
    _fresh_until.clear()


async def fetch_current_weather(lat: float = LAT, lon: float = LON, mine_name: str = "Dongri Buzurg") -> Optional[Dict[str, Any]]:
    """
    Fetches real-time weather data from OpenWeatherMap using httpx.AsyncClient.
    Returns normalized LiveWeatherData-compatible dict or None on failure/disabled.
    """
    api_key = settings.OPENWEATHER_API_KEY
    if not api_key:
        return None

    url = f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}&appid={api_key}&units=metric"

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(url)

            if response.status_code == 200:
                data = response.json()
                rain_data = data.get("rain", {})
                rainfall = rain_data.get("1h", rain_data.get("3h", 0.0))
                now_utc = datetime.now(timezone.utc)
                return {
                    "temp": round(float(data.get("main", {}).get("temp", 0.0)), 1),
                    "feelsLike": round(float(data.get("main", {}).get("feels_like", 0.0)), 1),
                    "humidity": int(data.get("main", {}).get("humidity", 0)),
                    "rainfallMm": round(float(rainfall), 1),
                    "weatherCondition": data.get("weather", [{}])[0].get("main", "Clear"),
                    "weatherIcon": data.get("weather", [{}])[0].get("icon", "01d"),
                    "windSpeedKmh": round(float(data.get("wind", {}).get("speed", 0.0)) * 3.6),
                    "city": f"{data.get('name') or mine_name} Station",
                    "isLive": True,
                    "stale": False,
                    "source": "OpenWeatherMap (Live via Backend Proxy)",
                    "lastUpdated": f"Live Stream • {now_utc.strftime('%H:%M UTC')}",
                    "as_of": now_utc.isoformat(),
                    # Legacy keys preserved for backward compatibility with existing callers
                    "temperature": float(data.get("main", {}).get("temp", 0.0)),
                    "rainfall": float(rainfall),
                    "windSpeed": float(data.get("wind", {}).get("speed", 0.0)),
                    "timestamp": now_utc.isoformat(),
                }
            else:
                print(f"[WEATHER] API returned status {response.status_code}")
                return None
    except httpx.TimeoutException:
        print("[WEATHER] Request timed out (3s limit). Using Last-Known-Good / fallback.")
        return None
    except Exception as e:
        print(f"[WEATHER] Failed to fetch: {e}")
        return None


async def get_mine_weather(
    mine_id: str = "dongri-buzurg",
    lat: float = LAT,
    lon: float = LON,
    mine_name: str = "Dongri Buzurg",
) -> Dict[str, Any]:
    """
    Returns weather telemetry for a mine:
    1. Fresh cached entry (<300s old) if available.
    2. Live upstream fetch if WEATHER_ENABLED=True & OPENWEATHER_API_KEY configured.
    3. Last-Known-Good (LKG) cached value marked stale=True if upstream fails/disabled.
    4. Calibrated station baseline if no LKG exists yet.
    Never hangs, never raises 500.
    """
    key = mine_id.lower().strip()
    now_mono = time.monotonic()

    # 1. Serve fresh entry without network call
    if key in _lkg_store and _fresh_until.get(key, 0.0) > now_mono:
        cached = dict(_lkg_store[key])
        cached["cache_hit"] = True
        return cached

    # 2. Attempt live fetch only when explicitly enabled
    if settings.WEATHER_ENABLED and settings.OPENWEATHER_API_KEY:
        live = await fetch_current_weather(lat=lat, lon=lon, mine_name=mine_name)
        if live is not None:
            seed_lkg_weather(key, live)
            return {**live, "cache_hit": False}

    # 3. Last-Known-Good fallback
    if key in _lkg_store:
        lkg = dict(_lkg_store[key])
        lkg["isLive"] = False
        lkg["stale"] = True
        lkg["cache_hit"] = True
        lkg["source"] = "Last-Known-Good Cache"
        lkg["lastUpdated"] = f"LKG Fallback • {lkg.get('as_of', 'cached')}"
        return lkg

    # 4. Deterministic offline station baseline
    baseline = _baseline_weather(mine_name)
    baseline["cache_hit"] = False
    return baseline
