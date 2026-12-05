"""
Gemini Text Generation Adapter with Config-Driven Models, Canonical Caching & Coalescing.

- Reads active model list from settings.gemini_models_list (env GEMINI_MODELS) — no hardcoded retired models.
- Explicit canonical SHA-256 cache keys (model list + temperature + normalized prompt).
- Bounded TTLCache (256 entries, 3600s TTL) holding immutable values.
- In-flight coalescing prevents stampeding duplicate upstream requests.
- Fallback payloads are never cached and never labeled as Gemini output.
"""

import asyncio
import hashlib
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from cachetools import TTLCache
from app.core.config import settings

# Bounded TTL cache storing immutable result dicts (1h TTL)
_gemini_cache: TTLCache = TTLCache(maxsize=256, ttl=3600)
# Coalesce identical concurrent in-flight requests
_inflight_futures: Dict[str, asyncio.Future] = {}


def build_gemini_cache_key(prompt: str, model_names: List[str], temperature: float) -> str:
    """Explicit canonical SHA-256 key builder (never infers keys from arbitrary kwargs)."""
    normalized_prompt = " ".join(prompt.split())
    payload = f"{','.join(model_names)}|{temperature:.2f}|{normalized_prompt}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clear_gemini_cache() -> None:
    """Explicit cache clear helper for tests and admin resets."""
    _gemini_cache.clear()


async def generate_text(
    prompt: str,
    *,
    model_names: Optional[List[str]] = None,
    temperature: float = 0.2,
    timeout_s: float = 5.0,
) -> Dict[str, Any]:
    """
    Async Gemini text generation adapter with TTL caching and in-flight coalescing.
    Returns a fresh dict per call (cached entry is never mutated).
    """
    t0 = time.perf_counter()
    models = list(model_names or settings.gemini_models_list)
    cache_key = build_gemini_cache_key(prompt, models, temperature)

    # 1. Check L1 TTL cache (return shallow copy + response-time metadata)
    cached = _gemini_cache.get(cache_key)
    if cached is not None:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            **cached,
            "fallback_reason": None,
            "cache_hit": True,
            "latency_ms": elapsed_ms,
        }

    api_key = settings.GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            "text": None,
            "source": "MOIL Central Geological Engine (Deterministic Sausar Model)",
            "status": "CALIBRATED_FALLBACK",
            "fallback_reason": "no_key",
            "api_key_configured": False,
            "cache_hit": False,
            "latency_ms": elapsed_ms,
            "as_of": datetime.now(timezone.utc).isoformat(),
        }

    # 2. Check in-flight coalescing
    existing_fut = _inflight_futures.get(cache_key)
    if existing_fut is not None:
        base_result = await asyncio.shield(existing_fut)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            **base_result,
            "cache_hit": base_result.get("status") == "LIVE_AI",
            "latency_ms": elapsed_ms,
        }

    loop = asyncio.get_running_loop()
    fut: asyncio.Future = loop.create_future()
    _inflight_futures[cache_key] = fut

    try:
        # Decision: Keep google-generativeai behind generate_text() until after demo since
        # live GEMINI_API_KEY verification is deferred until a key is provisioned.
        import google.generativeai as genai
        genai.configure(api_key=api_key)

        live_payload: Optional[Dict[str, Any]] = None
        last_err: Optional[Exception] = None
        saw_timeout = False

        for m_name in models:
            try:
                model = genai.GenerativeModel(m_name)
                async with asyncio.timeout(timeout_s):
                    response = await model.generate_content_async(prompt)
                if response and getattr(response, "text", None):
                    live_payload = {
                        "text": response.text.strip(),
                        "model": m_name,
                        "source": f"Google Gemini ({m_name})",
                        "status": "LIVE_AI",
                        "fallback_reason": None,
                        "api_key_configured": True,
                        "as_of": datetime.now(timezone.utc).isoformat(),
                    }
                    break
            except TimeoutError as ex:
                saw_timeout = True
                last_err = ex
                continue
            except Exception as ex:
                last_err = ex
                continue

        if live_payload is not None:
            _gemini_cache[cache_key] = live_payload
            if not fut.done():
                fut.set_result(live_payload)
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
            return {
                **live_payload,
                "cache_hit": False,
                "latency_ms": elapsed_ms,
            }

        reason = "timeout" if saw_timeout and isinstance(last_err, TimeoutError) else "error"
        fallback_payload = {
            "text": None,
            "source": "MOIL Central Geological Engine (Deterministic Sausar Model)",
            "status": "FALLBACK_ACTIVATED",
            "fallback_reason": reason,
            "api_key_configured": True,
            "error": str(last_err) if last_err else "Empty model response",
            "as_of": datetime.now(timezone.utc).isoformat(),
        }
        if not fut.done():
            fut.set_result(fallback_payload)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            **fallback_payload,
            "cache_hit": False,
            "latency_ms": elapsed_ms,
        }
    except TimeoutError as e:
        fallback_payload = {
            "text": None,
            "source": "MOIL Central Geological Engine (Deterministic Sausar Model)",
            "status": "FALLBACK_ACTIVATED",
            "fallback_reason": "timeout",
            "api_key_configured": bool(api_key),
            "error": str(e),
            "as_of": datetime.now(timezone.utc).isoformat(),
        }
        if not fut.done():
            fut.set_result(fallback_payload)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            **fallback_payload,
            "cache_hit": False,
            "latency_ms": elapsed_ms,
        }
    except Exception as e:
        fallback_payload = {
            "text": None,
            "source": "MOIL Central Geological Engine (Deterministic Sausar Model)",
            "status": "FALLBACK_ACTIVATED",
            "fallback_reason": "error",
            "api_key_configured": bool(api_key),
            "error": str(e),
            "as_of": datetime.now(timezone.utc).isoformat(),
        }
        if not fut.done():
            fut.set_result(fallback_payload)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return {
            **fallback_payload,
            "cache_hit": False,
            "latency_ms": elapsed_ms,
        }
    finally:
        _inflight_futures.pop(cache_key, None)
