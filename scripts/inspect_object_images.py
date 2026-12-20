import os
import json
from PIL import Image

FLUTTER_ASSETS_DIR = r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets"
MANIFEST_PATH = os.path.join(FLUTTER_ASSETS_DIR, "metadata", "game_assets_manifest.json")

def inspect_all_objects():
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    print(f"Total manifest entries: {len(manifest['assets'])}")

    # Check original filenames in manifest
    orig_names = {}
    for entry in manifest["assets"]:
        orig_names[entry["path"]] = entry

    # Inspect images in objects directory
    objects_dir = os.path.join(FLUTTER_ASSETS_DIR, "images", "objects")
    object_files = [os.path.join(objects_dir, f) for f in os.listdir(objects_dir) if f.lower().endswith(".png")]

    print(f"Total files in objects directory: {len(object_files)}")

    large_standalone = []
    for full_path in object_files:
        rel_path = os.path.relpath(full_path, FLUTTER_ASSETS_DIR).replace("\\", "/")
        manifest_info = orig_names.get(rel_path, {})
        orig = manifest_info.get("original_filename", "")

        try:
            with Image.open(full_path) as img:
                w, h = img.size
                bbox = img.getbbox()
                if bbox:
                    bw = bbox[2] - bbox[0]
                    bh = bbox[3] - bbox[1]
                else:
                    bw, bh = w, h

                aspect = round(bw / float(bh), 2) if bh > 0 else 0

                # Check for vehicle-like proportions (width >= 400, aspect ratio 1.3 to 2.8)
                if bw >= 350 and 1.3 <= aspect <= 3.2:
                    large_standalone.append({
                        "id": manifest_info.get("asset_id", 0),
                        "path": rel_path,
                        "orig": orig,
                        "w": w,
                        "h": h,
                        "bw": bw,
                        "bh": bh,
                        "aspect": aspect,
                    })
        except Exception as e:
            pass

    print(f"\nFound {len(large_standalone)} vehicle-proportioned stand-alone object cutouts:")
    for item in large_standalone:
        print(f"ID {item['id']}: {item['path']} | Orig: {item['orig']} | BBox: {item['bw']}x{item['bh']} (Aspect: {item['aspect']})")

if __name__ == "__main__":
    inspect_all_objects()
