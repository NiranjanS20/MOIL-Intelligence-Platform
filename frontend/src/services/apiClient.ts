/**
 * API Client for Dongri Buzurg Backend
 * Thin fetch wrapper that unwraps the Envelope response format.
 * Features in-memory client-side caching (120s TTL) and in-flight de-duplication
 * with per-consumer abort signals and role/user-safe cache isolation.
 */

import { getAuthHeader, logoutUser, getStoredUser } from './authService';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export interface Envelope<T> {
  success: boolean;
  data: T | null;
  meta: { model_version: string; computed_at: string } | null;
  error: { code: string; message: string } | null;
}

export class ApiError extends Error {
  code: string;
  status: number;
  
  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

// ---------------------------------------------------------------------------
// Client Cache & In-Flight De-Duplication Store
// ---------------------------------------------------------------------------
interface CacheEntry<T> {
  data: T;
  expiresAt: number;
}

const CACHE_TTL_MS = 120_000; // 120 seconds TTL
const getCache = new Map<string, CacheEntry<any>>();
const inFlightRequests = new Map<string, Promise<any>>();

/**
 * Builds a cache key fingerprint: method:path:role:userId
 * Strictly avoids storing raw JWT tokens in cache keys.
 */
export function getCacheKey(method: string, path: string): string {
  const user = getStoredUser();
  const role = user?.role || 'anonymous';
  const userId = user?.sub || 'anonymous';
  return `${method}:${path}:${role}:${userId}`;
}

/**
 * Clears the client-side memory cache and in-flight promises.
 * Triggered on login, logout, role change, 401, and state mutations.
 */
export function clearClientCache(): void {
  getCache.clear();
  inFlightRequests.clear();
}

// Listen for cross-component auth events
if (typeof window !== 'undefined') {
  window.addEventListener('auth:unauthorized', clearClientCache);
  window.addEventListener('auth:logout', clearClientCache);
  window.addEventListener('auth:login', clearClientCache);
}

/**
 * Allows a consumer to cancel their promise subscription without cancelling
 * the shared in-flight fetch for other consumers.
 */
function raceAbort<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise;
  if (signal.aborted) {
    return Promise.reject(new DOMException('Aborted', 'AbortError'));
  }
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => {
      signal.removeEventListener('abort', onAbort);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    signal.addEventListener('abort', onAbort);
    promise.then(
      res => {
        signal.removeEventListener('abort', onAbort);
        resolve(res);
      },
      err => {
        signal.removeEventListener('abort', onAbort);
        reject(err);
      }
    );
  });
}

/**
 * Typed fetch wrapper. Unwraps the Envelope and returns only the data payload.
 * Serves from 120s in-memory cache if available; de-duplicates concurrent calls.
 * Throws ApiError on failure.
 */
export async function apiGet<T>(
  path: string,
  signal?: AbortSignal,
  options?: { skipCache?: boolean }
): Promise<T> {
  const cacheKey = getCacheKey('GET', path);
  const now = Date.now();

  // 1. Check L1 client cache
  if (!options?.skipCache) {
    const cached = getCache.get(cacheKey);
    if (cached && cached.expiresAt > now) {
      return raceAbort(Promise.resolve(cached.data as T), signal);
    }
  }

  // 2. Check in-flight requests for de-duplication
  let inFlight = inFlightRequests.get(cacheKey);
  if (!inFlight) {
    inFlight = (async () => {
      const url = `${API_BASE_URL}${path}`;
      const response = await fetch(url, {
        method: 'GET',
        headers: {
          'Accept': 'application/json',
          ...getAuthHeader(),
        },
      });

      if (response.status === 401) {
        clearClientCache();
        logoutUser();
        window.dispatchEvent(new Event('auth:unauthorized'));
      }

      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new ApiError(
          body?.error?.message || body?.detail || `HTTP ${response.status}`,
          body?.error?.code || 'HTTP_ERROR',
          response.status
        );
      }

      const json: any = await response.json();
      let resultData: T;

      if (json && typeof json === 'object' && 'success' in json) {
        if (!json.success || json.error) {
          throw new ApiError(
            json.error?.message || 'Unknown API error',
            json.error?.code || 'API_ERROR',
            response.status
          );
        }
        resultData = (json.data !== undefined ? json.data : json) as T;
      } else {
        resultData = json as T;
      }

      // Store in memory cache
      getCache.set(cacheKey, {
        data: resultData,
        expiresAt: Date.now() + CACHE_TTL_MS,
      });

      return resultData;
    })().finally(() => {
      inFlightRequests.delete(cacheKey);
    });

    inFlightRequests.set(cacheKey, inFlight);
  }

  return raceAbort(inFlight, signal);
}

/**
 * Typed POST wrapper for mutations and simulations.
 * Clears L1 client cache by default on completion unless preserveCache=true (e.g. pure read simulations).
 */
export async function apiPost<T>(
  path: string,
  body: unknown,
  signal?: AbortSignal,
  options?: { preserveCache?: boolean }
): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Accept': 'application/json',
      'Content-Type': 'application/json',
      ...getAuthHeader(),
    },
    body: JSON.stringify(body),
    signal,
  });

  if (response.status === 401) {
    clearClientCache();
    logoutUser();
    window.dispatchEvent(new Event('auth:unauthorized'));
  }
  
  if (!response.ok) {
    const respBody = await response.json().catch(() => ({}));
    throw new ApiError(
      respBody?.error?.message || respBody?.detail || `HTTP ${response.status}`,
      respBody?.error?.code || 'HTTP_ERROR',
      response.status
    );
  }
  
  const postJson: any = await response.json();

  if (!options?.preserveCache) {
    clearClientCache();
  }
  
  if (postJson && typeof postJson === 'object' && 'success' in postJson) {
    if (!postJson.success || postJson.error) {
      throw new ApiError(
        postJson.error?.message || 'Unknown API error',
        postJson.error?.code || 'API_ERROR',
        response.status
      );
    }
    return (postJson.data !== undefined ? postJson.data : postJson) as T;
  }
  
  return postJson as T;
}

/**
 * Simple GET for endpoints that don't use the Envelope format (e.g. /health)
 */
export async function apiGetRaw<T>(path: string, signal?: AbortSignal): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const response = await fetch(url, {
    method: 'GET',
    headers: {
      'Accept': 'application/json',
      ...getAuthHeader(),
    },
    signal,
  });

  if (response.status === 401) {
    clearClientCache();
    logoutUser();
    window.dispatchEvent(new Event('auth:unauthorized'));
  }

  if (!response.ok) {
    throw new ApiError(`HTTP ${response.status}`, 'HTTP_ERROR', response.status);
  }

  return response.json();
}

/**
 * Simple POST for endpoints that don't use the Envelope format.
 * Automatically clears L1 client cache unless preserveCache=true.
 */
export async function apiPostRaw<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  options?: { preserveCache?: boolean }
): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Accept': 'application/json',
      'Content-Type': 'application/json',
      ...getAuthHeader(),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal,
  });

  if (response.status === 401) {
    clearClientCache();
    logoutUser();
    window.dispatchEvent(new Event('auth:unauthorized'));
  }

  if (!response.ok) {
    const respBody = await response.json().catch(() => ({}));
    throw new ApiError(
      respBody?.error?.message || respBody?.detail || `HTTP ${response.status}`,
      respBody?.error?.code || 'HTTP_ERROR',
      response.status
    );
  }

  if (!options?.preserveCache) {
    clearClientCache();
  }

  return response.json();
}

/**
 * Simple PATCH for admin/operational mutations; always clears L1 client cache.
 */
export async function apiPatchRaw<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const response = await fetch(url, {
    method: 'PATCH',
    headers: {
      'Accept': 'application/json',
      'Content-Type': 'application/json',
      ...getAuthHeader(),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal,
  });

  if (response.status === 401) {
    clearClientCache();
    logoutUser();
    window.dispatchEvent(new Event('auth:unauthorized'));
  }

  if (!response.ok) {
    const respBody = await response.json().catch(() => ({}));
    throw new ApiError(
      respBody?.error?.message || respBody?.detail || `HTTP ${response.status}`,
      respBody?.error?.code || 'HTTP_ERROR',
      response.status
    );
  }

  clearClientCache();
  return response.json();
}
