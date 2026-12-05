import httpx

r1 = httpx.get("http://127.0.0.1:8008/static/prospectivity_heatmap.png")
etag = r1.headers.get("etag")
print("First GET:")
print("Status:", r1.status_code)
print("Cache-Control:", r1.headers.get("cache-control"))
print("ETag:", etag)

r2 = httpx.get("http://127.0.0.1:8008/static/prospectivity_heatmap.png", headers={"If-None-Match": etag})
print("\nRevalidation GET with If-None-Match:")
print("Status:", r2.status_code)
print("Cache-Control:", r2.headers.get("cache-control"))
print("ETag:", r2.headers.get("etag"))

