import sqlite3
import numpy as np
from PIL import Image

conn = sqlite3.connect('data/assets.db')
c = conn.cursor()

ids = [51, 52, 53, 54, 55, 1]
for aid in ids:
    row = c.execute("SELECT id, filename, original_path FROM assets WHERE id=?", (aid,)).fetchone()
    if not row:
        print(f"ID {aid} not found")
        continue
    aid, fname, path = row
    try:
        im = Image.open(path)
        w, h = im.size
        # Bottom-right 10% x 10%
        crop_w = int(w * 0.10)
        crop_h = int(h * 0.10)
        br_box = (w - crop_w, h - crop_h, w, h)
        br_crop = im.crop(br_box)
        
        # Save crop for inspection
        crop_out = f"reports/validation/br_corner_{aid}.png"
        br_crop.save(crop_out)
        
        # Analyze pixel statistics of bottom-right
        arr = np.array(br_crop.convert("RGBA"))
        alpha = arr[:, :, 3]
        rgb = arr[:, :, :3]
        print(f"Asset {aid} ({fname}): size=({w}x{h}), crop=({crop_w}x{crop_h}) -> saved to {crop_out}")
        print(f"  Alpha min={alpha.min()}, max={alpha.max()}, mean={alpha.mean():.1f}")
        print(f"  RGB min={rgb.min()}, max={rgb.max()}, mean={rgb.mean():.1f}, std={rgb.std():.1f}")
    except Exception as e:
        print(f"Error on {aid}: {e}")
