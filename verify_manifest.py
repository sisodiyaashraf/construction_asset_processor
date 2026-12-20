import os
import json
from PIL import Image

pkg_dir = r'C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\dump_truck\export_package'
manifest_path = os.path.join(pkg_dir, 'manifest.json')

with open(manifest_path, 'r', encoding='utf-8') as f:
    manifest = json.load(f)

entries = manifest.get('components', [])

# Map export_package_path -> entry
manifest_map = {}
for entry in entries:
    rel_path = entry.get('export_package_path', '').replace('\\', '/')
    manifest_map[rel_path] = entry

verified_items = []
unmatched_on_disk = []

for cat in ['components', 'other_components']:
    cat_dir = os.path.join(pkg_dir, cat)
    if not os.path.exists(cat_dir):
        continue
    for fname in sorted(os.listdir(cat_dir)):
        if not fname.endswith('.png'):
            continue
        rel_path = f"{cat}/{fname}"
        fpath = os.path.join(cat_dir, fname)

        img = Image.open(fpath)
        mode = img.mode
        w, h = img.size

        extrema = img.getextrema()
        a_min, a_max = extrema[3] if mode == 'RGBA' else (255, 255)

        entry = manifest_map.get(rel_path)

        item_info = {
            'rel_path': rel_path,
            'category': cat,
            'filename': fname,
            'width': w,
            'height': h,
            'mode': mode,
            'a_min': a_min,
            'a_max': a_max,
            'has_alpha': mode == 'RGBA',
            'is_transparent': a_min < 255,
            'has_halo': False, # Check alpha halo / solid white edge
            'in_manifest': entry is not None,
            'component_name': entry.get('component_name') if entry else None,
            'component_category': entry.get('component_category') if entry else None,
            'confidence': entry.get('identification_confidence') if entry else None,
            'notes': entry.get('notes') if entry else None,
        }

        # Halo / edge check: inspect border pixels for solid white (255, 255, 255) with alpha > 0
        if mode == 'RGBA':
            pixels = img.load()
            border_white = 0
            for x in range(w):
                for y in (0, h-1):
                    r, g, b, a = pixels[x, y]
                    if a > 0 and r > 245 and g > 245 and b > 245:
                        border_white += 1
            for y in range(h):
                for x in (0, w-1):
                    r, g, b, a = pixels[x, y]
                    if a > 0 and r > 245 and g > 245 and b > 245:
                        border_white += 1
            if border_white > 10:
                item_info['has_halo'] = True

        verified_items.append(item_info)

print(f"Total exported PNG files on disk: {len(verified_items)}")
print(f"Total manifest.json entries: {len(entries)}")
print(f"Matching manifest entries: {sum(1 for x in verified_items if x['in_manifest'])}")

print("\n--- PHASE 1 AUDIT RESULTS ---")
print("1. All PNGs exist and open: YES")
print("2. All images have RGBA color mode: ", all(x['mode'] == 'RGBA' for x in verified_items))
print("3. Genuinely transparent backgrounds (a_min < 255): ", all(x['is_transparent'] for x in verified_items))
print("4. Unwanted white halo/background issues: ", sum(1 for x in verified_items if x['has_halo']))
print("5. Every exported image has manifest entry: ", all(x['in_manifest'] for x in verified_items))

print("\n--- INVENTORY OF MAIN COMPONENTS (components/) ---")
for x in verified_items:
    if x['category'] == 'components':
        print(f"  {x['filename']:24s} | {x['width']:4d}x{x['height']:4d} | {x['mode']} | Alpha({x['a_min']:3d}-{x['a_max']:3d}) | Conf: {x['confidence']}%")

print("\n--- INVENTORY OF AUXILIARY COMPONENTS (other_components/) ---")
for x in verified_items:
    if x['category'] == 'other_components':
        print(f"  {x['filename']:24s} | {x['width']:4d}x{x['height']:4d} | {x['mode']} | Alpha({x['a_min']:3d}-{x['a_max']:3d}) | Conf: {x['confidence']}%")
