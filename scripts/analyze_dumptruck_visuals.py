import os
import json
import math
from PIL import Image

FLUTTER_ASSETS_DIR = r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets"

def analyze_candidates():
    objects_dir = os.path.join(FLUTTER_ASSETS_DIR, "images", "objects")
    files = [f for f in os.listdir(objects_dir) if f.lower().endswith(".png")]

    candidates = []

    for f in files:
        path = os.path.join(objects_dir, f)
        try:
            with Image.open(path) as img:
                w, h = img.size
                bbox = img.getbbox()
                if not bbox:
                    continue
                bw = bbox[2] - bbox[0]
                bh = bbox[3] - bbox[1]
                aspect = bw / float(bh) if bh > 0 else 0

                # Dump trucks are side-view vehicle proportioned (width 400-1200, height 200-700, aspect 1.5 to 2.5)
                if 400 <= bw <= 1200 and 200 <= bh <= 700 and 1.5 <= aspect <= 2.5:
                    # Sample non-transparent pixels
                    cropped = img.crop(bbox).convert("RGBA")
                    data = list(cropped.getdata())
                    non_trans = [p for p in data if p[3] > 50]
                    total_pixels = len(non_trans)
                    if total_pixels < 20000:
                        continue

                    # Color analysis: Yellow/Orange/Red (typical construction truck colors)
                    yellow_count = 0
                    dark_count = 0 # tires/chassis
                    for r, g, b, a in non_trans:
                        if r > 150 and g > 100 and b < 100: # yellow/orange
                            yellow_count += 1
                        if r < 60 and g < 60 and b < 60: # tires/wheels/dark parts
                            dark_count += 1

                    yellow_ratio = round(yellow_count / float(total_pixels), 2)
                    dark_ratio = round(dark_count / float(total_pixels), 2)

                    candidates.append({
                        "file": f,
                        "rel_path": f"assets/images/objects/{f}",
                        "w": w,
                        "h": h,
                        "bw": bw,
                        "bh": bh,
                        "aspect": round(aspect, 2),
                        "yellow_ratio": yellow_ratio,
                        "dark_ratio": dark_ratio,
                    })
        except Exception as e:
            pass

    # Sort candidates by size and color profile
    candidates.sort(key=lambda x: x["bw"] * x["bh"], reverse=True)

    print(f"Top Dump Truck / Construction Vehicle candidates ({len(candidates)} total):")
    for c in candidates[:25]:
        print(f"  {c['file']} | BBox: {c['bw']}x{c['bh']} | Aspect: {c['aspect']} | Yellow: {c['yellow_ratio']} | Dark: {c['dark_ratio']}")

if __name__ == "__main__":
    analyze_candidates()
