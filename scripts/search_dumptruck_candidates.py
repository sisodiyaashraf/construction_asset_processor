import os
import json
from PIL import Image

FLUTTER_ASSETS_DIR = r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets"
MANIFEST_PATH = os.path.join(FLUTTER_ASSETS_DIR, "metadata", "game_assets_manifest.json")

def search_candidates():
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    print(f"Total manifest assets: {len(manifest['assets'])}")

    candidates = []

    # 1. Manifest search by keywords
    keywords = ["dump", "truck", "hauler", "tipper", "cargo", "lorry", "vehicle"]
    for entry in manifest["assets"]:
        orig = entry.get("original_filename", "").lower()
        path = entry.get("path", "").lower()
        cat = entry.get("category", "").lower()
        if any(kw in orig or kw in path for kw in ["dump", "truck", "tipper", "hauler"]):
            candidates.append(entry)

    print(f"Found {len(candidates)} manifest entries with vehicle/truck keywords:")
    for c in candidates:
        print(f"ID {c['asset_id']}: {c['path']} (orig: {c['original_filename']}) {c['width']}x{c['height']}")

    # 2. Scan all PNG files on disk to inspect dimensions and non-transparent content
    all_pngs = []
    for root, dirs, files in os.walk(os.path.join(FLUTTER_ASSETS_DIR, "images")):
        for file in files:
            if file.lower().endswith(".png"):
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, FLUTTER_ASSETS_DIR).replace("\\", "/")
                all_pngs.append((full_path, rel_path))

    print(f"\nTotal PNG images on disk: {len(all_pngs)}")

    # Check side-view vehicle proportion images (aspect ratio 1.2 to 2.5, width > 400)
    vehicle_shaped = []
    for full_path, rel_path in all_pngs:
        try:
            with Image.open(full_path) as img:
                w, h = img.size
                ratio = w / float(h) if h > 0 else 0
                if 1.2 <= ratio <= 3.0 and w >= 400 and h >= 200:
                    vehicle_shaped.append({
                        "path": rel_path,
                        "width": w,
                        "height": h,
                        "aspect_ratio": round(ratio, 2),
                        "mode": img.mode,
                    })
        except Exception as e:
            pass

    print(f"Found {len(vehicle_shaped)} PNGs with side-view vehicle aspect ratio (1.2-3.0, >=400px):")
    for v in vehicle_shaped[:30]:
        print(f"  {v['path']} ({v['width']}x{v['height']}, ratio {v['aspect_ratio']})")

if __name__ == "__main__":
    search_candidates()
