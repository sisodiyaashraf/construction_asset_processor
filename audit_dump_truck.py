import os
import json
from PIL import Image

pkg_dir = r'C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\dump_truck\export_package'
manifest_path = os.path.join(pkg_dir, 'manifest.json')

with open(manifest_path, 'r', encoding='utf-8') as f:
    manifest = json.load(f)

manifest_components = manifest.get('components', {})

inventory = []
for cat in ['components', 'other_components']:
    cat_dir = os.path.join(pkg_dir, cat)
    if not os.path.exists(cat_dir):
        continue
    for fname in sorted(os.listdir(cat_dir)):
        if not fname.endswith('.png'):
            continue
        fpath = os.path.join(cat_dir, fname)
        img = Image.open(fpath)
        mode = img.mode
        w, h = img.size

        cname = os.path.splitext(fname)[0]
        in_manifest = cname in manifest_components

        extrema = img.getextrema()
        a_min, a_max = extrema[3] if mode == 'RGBA' else (255, 255)

        inventory.append({
            'category': cat,
            'name': cname,
            'filename': fname,
            'width': w,
            'height': h,
            'mode': mode,
            'a_min': a_min,
            'a_max': a_max,
            'in_manifest': in_manifest,
            'size_bytes': os.path.getsize(fpath)
        })

print(f"Total verified files on disk: {len(inventory)}")
print(f"Total entries in manifest.json: {len(manifest_components)}")
print(f"Verified main components count: {manifest.get('verified_main_components_count')}")
print(f"Verified other components count: {manifest.get('verified_other_components_count')}")
print(f"Total verified export components: {manifest.get('total_verified_export_components')}")

print("\n--- MAIN COMPONENTS (40 files) ---")
for item in inventory:
    if item['category'] == 'components':
        print(f"  {item['filename']:24s} | {item['width']:4d}x{item['height']:4d} | {item['mode']} | Alpha({item['a_min']:3d}-{item['a_max']:3d}) | Manifest: {item['in_manifest']}")

print("\n--- OTHER COMPONENTS (24 files) ---")
for item in inventory:
    if item['category'] == 'other_components':
        print(f"  {item['filename']:24s} | {item['width']:4d}x{item['height']:4d} | {item['mode']} | Alpha({item['a_min']:3d}-{item['a_max']:3d}) | Manifest: {item['in_manifest']}")
