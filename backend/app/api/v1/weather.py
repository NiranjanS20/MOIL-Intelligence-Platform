from typing import Optional
from fastapi import APIRouter, Query
from app.services.weather_service import get_mine_weather, LAT, LON

router = APIRouter()


@router.get("/{mine_id}")
async def get_weather_for_mine(
    mine_id: str,
    lat: float = Query(default=LAT),
    lon: float = Query(default=LON),
    mine_name: Optional[str] = Query(default=None),
):
    """Backend-only weather telemetry endpoint with Last-Known-Good (LKG) resilience."""
    display_name = mine_name or mine_id.replace("-", " ").title()
    return await get_mine_weather(mine_id=mine_id, lat=lat, lon=lon, mine_name=display_name)


@router.get("")
async def get_default_weather(
    lat: float = Query(default=LAT),
    lon: float = Query(default=LON),
):
    """Default weather telemetry endpoint (Dongri Buzurg)."""
    return await get_mine_weather(mine_id="dongri-buzurg", lat=lat, lon=lon, mine_name="Dongri Buzurg")
