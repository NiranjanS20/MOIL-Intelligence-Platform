"""Optimize landing/workspace images to WebP, compress hero video, and subset Material Symbols font."""
import os
import re
import subprocess
import urllib.request
import urllib.parse
from PIL import Image
import imageio_ffmpeg


PUBLIC_ASSETS = os.path.join("frontend", "public", "assets")
PUBLIC_DIR = os.path.join("frontend", "public")
FONT_OUT = os.path.join(PUBLIC_DIR, "fonts", "material-symbols-outlined.woff2")


def collect_material_icons() -> list[str]:
    icons = set()
    # Known dynamic icons from ternaries / helpers across components
    icons.update({
        "check_circle", "warning", "error", "dangerous", "info",
        "expand_less", "expand_more",
        "dark_mode", "light_mode", "sunny",
        "diamond", "eco", "thermostat", "air", "terrain",
        "layers", "analytics", "shield", "tune", "map", "psychology", "description",
        "construction", "lock", "refresh", "science", "inventory_2", "location_on",
        "open_in_new", "dashboard",
    })
    for root, _, files in os.walk(os.path.join("frontend", "src")):
        for f in files:
            if not f.endswith((".ts", ".tsx")):
                continue
            path = os.path.join(root, f)
            txt = open(path, "r", encoding="utf-8", errors="ignore").read()
            # 1. Direct text inside material-symbols-outlined span
            for m in re.finditer(r"material-symbols-outlined[^>]*>\s*([a-z0-9_]+)\s*<", txt):
                icons.add(m.group(1))
            # 2. Ternaries inside material-symbols-outlined span
            for m in re.finditer(r"material-symbols-outlined[^>]*>([\s\S]{0,300}?)<\/span>", txt):
                block = m.group(1)
                for sm in re.finditer(r"['\"]([a-z][a-z0-9_]+)['\"]", block):
                    icons.add(sm.group(1))
            # 3. icon / accentIcon / watermarkIcon / *Icon object properties
            for m in re.finditer(r"(?:[A-Za-z]*[Ii]con)\s*:\s*['\"]([a-z0-9_]+)['\"]", txt):
                icons.add(m.group(1))
            # 4. FILTER_ICONS or similar icon record maps
            for m in re.finditer(r"_ICONS[^{]*\{([\s\S]{0,400}?)\}", txt):
                for sm in re.finditer(r":\s*['\"]([a-z0-9_]+)['\"]", m.group(1)):
                    icons.add(sm.group(1))
            # 5. Any switch returning icon names
            for m in re.finditer(r"case\s+['\"][^'\"]+['\"]\s*:\s*return\s*['\"]([a-z0-9_]+)['\"]", txt):
                icons.add(m.group(1))
            # 6. Dynamic ternary right after material-symbols-outlined spans on multiple lines
            for m in re.finditer(r"['\"](verified_user|health_and_safety|monitoring|bolt|electric_bolt|crisis_alert|notifications_active|arrow_upward|arrow_downward|trending_up|trending_down|trending_flat|check_circle|cancel|schedule|hourglass_empty|public|factory|engineering|water_drop|rainy|cloud|wb_sunny)['\"]", txt):
                icons.add(m.group(1))

    # Filter out non-icon identifiers if any crept in
    excluded = {"admin", "industry_viewer"}
    cleaned = sorted(
        i for i in icons
        if i not in excluded
        and re.fullmatch(r"[a-z][a-z0-9_]*", i)
        and not i.startswith("text_")
        and not i.startswith("bg_")
    )
    return cleaned


def subset_material_font(icons: list[str]) -> None:
    os.makedirs(os.path.dirname(FONT_OUT), exist_ok=True)
    # Google Fonts requires icon_names alphabetically sorted
    icon_param = ",".join(sorted(icons))
    url = (
        "https://fonts.googleapis.com/css2?"
        + urllib.parse.urlencode({
            "family": "Material Symbols Outlined:opsz,wght,FILL,GRAD@24,400,0..1,0",
            "icon_names": icon_param,
        })
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        css = resp.read().decode("utf-8")
    m = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", css)
    if not m:
        raise RuntimeError(f"Could not find font URL in Google Fonts CSS response:\n{css[:500]}")
    woff2_url = m.group(1)
    with urllib.request.urlopen(urllib.request.Request(woff2_url), timeout=20) as resp:
        data = resp.read()
    with open(FONT_OUT, "wb") as f:
        f.write(data)
    print(f"[FONT] Downloaded subset Material Symbols Outlined ({len(icons)} icons) -> {FONT_OUT} ({len(data):,} bytes)")


def convert_images_to_webp() -> None:
    targets = [
        # (src_rel, dst_rel, max_width, quality)
        ("dongri-buzurg-mine.png", "dongri-buzurg-mine.webp", 1280, 82),
        ("dongri-buzurg-night.png", "dongri-buzurg-night.webp", 1280, 80),
        ("dongri-buzurg-night.jpg", "dongri-buzurg-night-card.webp", 800, 80),
        ("balaghat-mine.jpg", "balaghat-mine.webp", 800, 80),
        ("beldongri-mine.jpg", "beldongri-mine.webp", 800, 80),
        ("chikla-mine.jpg", "chikla-mine.webp", 800, 80),
        ("gumgaon-mine.jpg", "gumgaon-mine.webp", 800, 80),
        ("kandri-mine.jpg", "kandri-mine.webp", 800, 80),
        ("mansar-mine.jpg", "mansar-mine.webp", 800, 80),
        ("sitapatore-mine.jpg", "sitapatore-mine.webp", 800, 80),
        ("tirodi-mine.jpg", "tirodi-mine.webp", 800, 80),
        ("ukwa-mine.jpg", "ukwa-mine.webp", 800, 80),
        ("india-moil-map.png", "india-moil-map.webp", 960, 82),
        ("satyameva_jayate_white.png", "satyameva_jayate_white.webp", 256, 85),
        ("satyameva_jayate.png", "satyameva_jayate.webp", 256, 85),
        ("filter_bar_mining_bg.jpg", "filter_bar_mining_bg.webp", 1280, 80),
        ("mine_environment_landscape.jpg", "mine_environment_landscape.webp", 1280, 80),
        ("site_profile_mine_bg.jpg", "site_profile_mine_bg.webp", 1280, 80),
        ("status_editorial_collage.jpg", "status_editorial_collage.webp", 1280, 80),
    ]
    total_before = 0
    total_after = 0
    for src_name, dst_name, max_w, q in targets:
        src = os.path.join(PUBLIC_ASSETS, src_name)
        dst = os.path.join(PUBLIC_ASSETS, dst_name)
        if not os.path.exists(src):
            print(f"[IMG] SKIP missing {src}")
            continue
        before = os.path.getsize(src)
        total_before += before
        with Image.open(src) as im:
            w, h = im.size
            if w > max_w:
                new_h = round(h * (max_w / w))
                im = im.resize((max_w, new_h), Image.Resampling.LANCZOS)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
            else:
                im = im.convert("RGB")
            im.save(dst, "WEBP", quality=q, method=6)
        after = os.path.getsize(dst)
        total_after += after
        print(f"[IMG] {src_name:<35} {before:>9,} B -> {dst_name:<35} {after:>9,} B (-{100*(before-after)/before:.1f}%)")
    print(f"[IMG] TOTAL: {total_before:,} B -> {total_after:,} B (-{100*(total_before-total_after)/total_before:.1f}%)")


def compress_hero_video() -> None:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    src = os.path.join(PUBLIC_DIR, "ff31-6f36-40d6-8de9-cbcd69e6527b.mp4")
    dst = os.path.join(PUBLIC_ASSETS, "hero-bg-optimized.mp4")
    if not os.path.exists(src):
        print(f"[VID] SKIP missing {src}")
        return
    before = os.path.getsize(src)
    cmd = [
        ffmpeg, "-y", "-i", src,
        "-vf", "scale='min(1280,iw)':-2",
        "-c:v", "libx264", "-preset", "slow", "-crf", "30",
        "-an", "-movflags", "+faststart",
        dst,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    after = os.path.getsize(dst)
    print(f"[VID] {src} ({before:,} B) -> {dst} ({after:,} B, -{100*(before-after)/before:.1f}%)")


if __name__ == "__main__":
    import sys
    icons = collect_material_icons()
    print(f"[FONT] Collected {len(icons)} unique icon names:\n  " + ",".join(icons))
    subset_material_font(icons)
    if "--font-only" not in sys.argv:
        convert_images_to_webp()
        compress_hero_video()
