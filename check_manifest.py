import json

with open(r'C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\dump_truck\export_package\manifest.json', 'r', encoding='utf-8') as f:
    m = json.load(f)

print("MANIFEST COMPONENTS:")
for c in m['components']:
    p = c.get('export_package_path')
    name = c.get('component_name')
    bounds = c.get('crop_bounds')
    src = c.get('source_filename')
    print(f"{p:35s} | {name:20s} | bounds: {bounds} | src: {src[:40]}")
