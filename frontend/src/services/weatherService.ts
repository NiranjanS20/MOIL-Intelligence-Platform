// ==============================================================================
// MOIL Weather Telemetry Service - Backend Proxy with Last-Known-Good (LKG)
// All OpenWeatherMap upstream calls happen strictly on the backend.
// No API keys or direct api.openweathermap.org calls exist in the browser bundle.
// ==============================================================================

import { apiGetRaw } from './apiClient';

export interface LiveWeatherData {
  temp: number; // in °C
  feelsLike: number;
  humidity: number; // in %
  rainfallMm: number; // in mm (1h or 3h)
  weatherCondition: string; // e.g. "Scattered Clouds", "Heavy Rain"
  weatherIcon: string;
  windSpeedKmh: number;
  city: string;
  isLive: boolean;
  stale?: boolean;
  source?: string;
  lastUpdated: string;
  as_of?: string;
}

// Fallback baseline for Dongri Buzurg (Bhandara District, Maharashtra)
const FALLBACK_DONGRI_WEATHER: LiveWeatherData = {
  temp: 31.4,
  feelsLike: 34.2,
  humidity: 68,
  rainfallMm: 4.2,
  weatherCondition: 'Partly Cloudy',
  weatherIcon: '02d',
  windSpeedKmh: 14.5,
  city: 'Bhandara (Dongri Buzurg)',
  isLive: false,
  stale: true,
  source: 'MOIL Station Baseline (Offline)',
  lastUpdated: 'Fallback Baseline (Offline)',
};

/**
 * Fetch real-time weather via backend proxy endpoint (/api/v1/weather/{mineId}),
 * which handles upstream OpenWeatherMap requests + Last-Known-Good (LKG) caching.
 */
export async function fetchLiveMineWeather(
  lat: number = 21.554,
  lon: number = 79.702,
  mineName: string = 'Dongri Buzurg',
  mineId: string = 'dongri-buzurg'
): Promise<LiveWeatherData> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 4000);

  try {
    const query = `lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}&mine_name=${encodeURIComponent(mineName)}`;
    const data = await apiGetRaw<LiveWeatherData>(
      `/weather/${encodeURIComponent(mineId)}?${query}`,
      controller.signal
    );
    return data;
  } catch (err) {
    console.warn('[MOIL Weather] Backend weather endpoint unreachable, using offline baseline:', err);
    return {
      ...FALLBACK_DONGRI_WEATHER,
      city: `${mineName} Station`,
    };
  } finally {
    clearTimeout(timeout);
  }
}
