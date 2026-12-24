"""Verify Phase 17.0 baseline and inspect palettes/scales for Phase 17.2."""

import json
import pathlib
import numpy as np
from PIL import Image

ROOT = pathlib.Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v1"
V1_META = V1_ROOT / "metadata"

regen = json.loads((V1_META / "needs_regeneration_report.json").read_text(encoding="utf-8"))
print("NEEDS_REGEN COUNT:", regen["needs_regeneration_count"])
for i, item in enumerate(regen["items"]):
    print(f"  {i:02d}. [{item['bucket']}] {item['filename']} -> {item['reason']}")

# Vehicle scale baselines
vehicles = [
    ("cement_mixer_truck_v1", ROOT / "output/prepared_sprites/cement_mixer_truck_v1/master/cement_mixer_truck_master.png"),
    ("mobile_crane_v6_1_1", ROOT / "output/prepared_sprites/mobile_crane_v6_1_1/master/mobile_crane_v6_1_1_master_vehicle.png"),
    ("backhoe_loader_v2", ROOT / "output/prepared_sprites/backhoe_loader_v2/master/backhoe_loader_v2_master.png"),
]
print("\nVEHICLE SCALE REFERENCES:")
for vname, vp in vehicles:
    if vp.exists():
        arr = np.array(Image.open(vp).convert("RGBA"))
        ys, xs = np.where(arr[:, :, 3] > 20)
        print(f"  {vname}: w={xs.max()-xs.min()+1} x h={ys.max()-ys.min()+1} (canvas {arr.shape[1]}x{arr.shape[0]})")
    else:
        print(f"  {vname}: not at {vp}")

# Check exact palettes of the 13 needs_regeneration assets inside V1
print("\n13 ASSETS PALETTE / BOUNDS PROBE:")
for item in regen["items"]:
    fn = item["filename"]
    if fn.startswith("<"):
        continue
    p = V1_ROOT / item["bucket"] / fn
    arr = np.array(Image.open(p).convert("RGBA"))
    fg = arr[:, :, 3] > 50
    rgb = arr[:, :, :3][fg]
    med = np.median(rgb, axis=0).astype(int).tolist()
    p10 = np.percentile(rgb, 10, axis=0).astype(int).tolist()
    p90 = np.percentile(rgb, 90, axis=0).astype(int).tolist()
    print(f"  {fn}: dims={arr.shape[1]}x{arr.shape[0]} med={med} p10={p10} p90={p90}")
