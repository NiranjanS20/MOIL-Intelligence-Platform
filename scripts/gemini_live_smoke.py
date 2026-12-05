"""
Live Smoke-Test Script for Gemini Geological Copilot:
- Never prints or logs GEMINI_API_KEY.
- If GEMINI_API_KEY is unset, exits 0 cleanly while verifying fallback_reason='no_key' and fallback label.
- When GEMINI_API_KEY is set:
  1. Calls genai.list_models() (generateContent) to inspect live model availability.
  2. Reports if gemini-3.8-flash / thinking control is unsupported in legacy google-generativeai
     and proposes swapping behind generate_text() to google-genai.
  3. Prunes candidate chain to models actually present in list_models().
  4. Benchmarks uncached latency (p50/p95) and computes recommended timeout from measured p95.
"""
import asyncio
import inspect
import os
import statistics
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from app.core.config import settings
from app.services.gemini_service import clear_gemini_cache, generate_text


async def main():
    api_key = settings.GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "").strip()
    print("=" * 84)
    print("GEMINI LIVE SMOKE TEST & SDK CAPABILITY CHECK")
    print("=" * 84)
    print(f"GEMINI_API_KEY set: {bool(api_key)} (length={len(api_key) if api_key else 0})")
    print(f"Configured GEMINI_MODELS: {settings.gemini_models_list}")

    import google.generativeai as genai
    sig_params = set(inspect.signature(genai.GenerationConfig.__init__).parameters.keys())
    supports_thinking = any("think" in p.lower() for p in sig_params)
    print(f"Installed SDK: google-generativeai {getattr(genai, '__version__', 'unknown')} | thinking_config supported: {supports_thinking}")

    if not api_key:
        print("No GEMINI_API_KEY configured — verifying deterministic fallback behavior:")
        res = await generate_text("Smoke test prompt (no key)")
        print(
            f"  status={res['status']} | fallback_reason={res.get('fallback_reason')} | "
            f"source={res['source']} | cache_hit={res['cache_hit']}"
        )
        assert res["status"] == "CALIBRATED_FALLBACK"
        assert res.get("fallback_reason") == "no_key"
        assert "Gemini" not in res["source"]
        if not supports_thinking:
            print("NOTE: Legacy google-generativeai lacks thinking_config; migrate behind generate_text() to google-genai when testing live keys.")
        print("OK: Provision GEMINI_API_KEY in backend/.env or environment and re-run to test live API.")
        return

    genai.configure(api_key=api_key)
    print("Listing available generateContent models from SDK:")
    available = [
        m.name.replace("models/", "")
        for m in genai.list_models()
        if "generateContent" in getattr(m, "supported_generation_methods", [])
    ]
    print(f"  Discovered {len(available)} models: {available[:15]}")

    if "gemini-3.8-flash" not in available:
        print("  FINDING: 'gemini-3.8-flash' is not callable via legacy google-generativeai list_models().")
        print("  PROPOSAL: Swap SDK behind generate_text() adapter to 'google-genai' for Gemini 3.x & thinking_level control.")

    pruned = [m for m in settings.gemini_models_list if m in available]
    if not pruned:
        pruned = [m for m in available if "flash" in m.lower()][:2] or available[:2]
    print(f"  Pruned active model chain from list_models(): {pruned}")

    # Measure uncached latency across each pruned model (3 runs per model) and order chain by p50
    model_stats = []
    any_timeout = False
    for m in pruned:
        latencies = []
        for i in range(3):
            clear_gemini_cache()
            prompt = f"[{m}#{i+1}] In 1 concise sentence, summarize manganese exploration in the Sausar Group."
            res = await generate_text(prompt, model_names=[m], timeout_s=15.0)
            print(
                f"  Model={m} Run {i+1}: status={res['status']} | latency={res['latency_ms']}ms | "
                f"fallback_reason={res.get('fallback_reason')}"
            )
            if res.get("fallback_reason") == "timeout":
                any_timeout = True
            if res["status"] == "LIVE_AI" and res["text"]:
                latencies.append(res["latency_ms"])
        if latencies:
            s_l = sorted(latencies)
            p50 = statistics.median(s_l)
            p95 = s_l[int(0.95 * (len(s_l) - 1))]
            model_stats.append((p50, p95, m))
            print(f"  Model {m} stats (N={len(latencies)}): p50={p50:.1f}ms | p95={p95:.1f}ms")

    if any_timeout:
        print("  PROPOSAL: Timeout occurred on legacy google-generativeai; propose swapping behind generate_text() to google-genai (do not swap without approval).")

    assert model_stats, "No candidate Gemini model returned LIVE_AI output."
    model_stats.sort(key=lambda x: x[0])
    ordered_chain = [m for _, _, m in model_stats]
    fastest_p95 = max(p95 for _, p95, _ in model_stats)
    rec_timeout = max(5.0, round((fastest_p95 / 1000.0) * 2.5, 1))
    print(f"  Latency-ordered model chain (fastest p50 first): {ordered_chain} | recommended timeout_s={rec_timeout}s")

    if not supports_thinking:
        print("  Thinking comparison (default vs low): NOT SUPPORTED in legacy google-generativeai 0.8.6; requires google-genai swap.")

    # Verify cache hit on repeat using ordered chain
    clear_gemini_cache()
    probe = "Cache probe: summarize Sausar manganese exploration."
    r1 = await generate_text(probe, model_names=ordered_chain, timeout_s=rec_timeout)
    assert r1["status"] == "LIVE_AI" and r1["cache_hit"] is False
    cached_res = await generate_text(probe, model_names=ordered_chain, timeout_s=rec_timeout)
    assert cached_res["cache_hit"] is True
    print(f"  Cache Hit Check: latency={cached_res['latency_ms']}ms | cache_hit={cached_res['cache_hit']}")
    print("LIVE SMOKE TEST PASSED.")


if __name__ == "__main__":
    asyncio.run(main())
