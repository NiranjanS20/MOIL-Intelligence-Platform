"""Scan frontend/src for all image/video asset references and Material Symbols icon names."""
import os
import re

imgs = set()
icons = set()
dyn_icons = []

for root, _, files in os.walk("frontend/src"):
    for f in files:
        if f.endswith((".ts", ".tsx")):
            path = os.path.join(root, f)
            with open(path, "r", encoding="utf-8", errors="ignore") as fp:
                txt = fp.read()
            for m in re.finditer(r"""['"`](/[^'"`\s]+\.(?:png|jpg|jpeg|mp4|webp|avif))['"`]""", txt, re.I):
                imgs.add((f, m.group(1)))
            for m in re.finditer(r"""material-symbols-outlined[^>]*>\s*([^<{]+?)\s*<""", txt):
                icons.add(m.group(1).strip())
            for i, line in enumerate(txt.splitlines(), 1):
                if "material-symbols-outlined" in line and "{" in line.split("material-symbols-outlined", 1)[1]:
                    dyn_icons.append(f"{f}:{i}: {line.strip()[:120]}")
                # also capture icon: '...' fields used cleanly
                for im in re.finditer(r"""icon:\s*['"]([a-z0-9_]+)['"]""", line):
                    icons.add(im.group(1))

print("=== IMAGE / VIDEO REFERENCES IN frontend/src ===")
for f, u in sorted(imgs):
    print(f"  {f:<35} -> {u}")

print(f"\n=== MATERIAL SYMBOLS STATIC + OBJECT ICON NAMES ({len(icons)}) ===")
print(",".join(sorted(icons)))

print(f"\n=== DYNAMIC MATERIAL ICON LINES ({len(dyn_icons)}) ===")
for d in dyn_icons:
    print(" ", d)
