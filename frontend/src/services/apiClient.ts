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

export interface ReportWorkflowResult {
  status: 'downloaded' | 'pending' | 'unavailable' | 'error';
  message: string;
  reportId?: string;
}

/**
 * Fetch a protected download URL with Bearer auth and save it as a Blob download.
 */
export async function downloadAuthenticatedBlob(downloadPathOrUrl: string, fallbackFilename: string): Promise<void> {
  const url = downloadPathOrUrl.startsWith('/api/v1')
    ? downloadPathOrUrl
    : `${API_BASE_URL}${downloadPathOrUrl.startsWith('/') ? '' : '/'}${downloadPathOrUrl}`;
  const res = await fetch(url, {
    method: 'GET',
    headers: {
      ...getAuthHeader(),
    },
  });
  if (!res.ok) {
    throw new ApiError(`Download failed (HTTP ${res.status})`, 'HTTP_ERROR', res.status);
  }
  const blob = await res.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = fallbackFilename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

/**
 * Triggers report generation, polls status with Bearer auth, downloads PDF Blob when ready,
 * and returns a structured state including clean 503 demo-mode degradation.
 */
export async function generateAndDownloadReport(postPath: string): Promise<ReportWorkflowResult> {
  try {
    const startRes: any = await apiPostRaw(postPath, undefined, undefined, { preserveCache: true });
    if (startRes?.download_url) {
      await downloadAuthenticatedBlob(startRes.download_url, `${startRes.report_id || 'moil-report'}.pdf`);
      return { status: 'downloaded', message: 'Report downloaded.', reportId: startRes.report_id };
    }
    const reportId = startRes?.report_id;
    if (!reportId) {
      return { status: 'pending', message: 'Report job queued.' };
    }

    // Brief poll loop (up to 6s) before returning pending state
    for (let i = 0; i < 6; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      const statusRes: any = await apiGetRaw(`/reports/${encodeURIComponent(reportId)}`);
      if (statusRes?.status === 'generated' && statusRes?.download_url) {
        await downloadAuthenticatedBlob(statusRes.download_url, `${reportId}.pdf`);
        return { status: 'downloaded', message: `Report ${reportId} downloaded.`, reportId };
      }
      if (statusRes?.status === 'failed') {
        return { status: 'error', message: `Report ${reportId} failed to render.`, reportId };
      }
    }
    return { status: 'pending', message: `Report ${reportId} is still generating.`, reportId };
  } catch (err: any) {
    if (err instanceof ApiError && err.status === 503) {
      return {
        status: 'unavailable',
        message: 'PDF reporting is unavailable in demo mode (PostgreSQL database offline).',
      };
    }
    return { status: 'error', message: err?.message || 'Report request failed.' };
  }
}

let reportsAvailableCache: { val: boolean; expiresAt: number } | null = null;
let reportsAvailableInFlight: Promise<boolean> | null = null;

/**
 * Fetches /health once per 30s (coalesced across callers) to determine if
 * PostgreSQL-backed PDF reporting is available.
 */
export async function getReportsAvailable(): Promise<boolean> {
  const now = Date.now();
  if (reportsAvailableCache && now < reportsAvailableCache.expiresAt) {
    return reportsAvailableCache.val;
  }
  if (reportsAvailableInFlight) {
    return reportsAvailableInFlight;
  }
  reportsAvailableInFlight = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/health`, { method: 'GET' });
      if (!res.ok) return false;
      const body = await res.json();
      const ok = Boolean(body?.reports_available);
      reportsAvailableCache = { val: ok, expiresAt: Date.now() + 30_000 };
      return ok;
    } catch {
      reportsAvailableCache = { val: false, expiresAt: Date.now() + 10_000 };
      return false;
    } finally {
      reportsAvailableInFlight = null;
    }
  })();
  return reportsAvailableInFlight;
}
