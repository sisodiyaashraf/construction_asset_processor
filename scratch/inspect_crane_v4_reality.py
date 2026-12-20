"""Inspect every existing file in mobile_crane_v4/components/ and mobile_crane_v4/source_images/
to find which V4 components are broken collage dumps and where clean parts reside.
"""

from __future__ import annotations

from pathlib import Path
import cv2
import numpy as np
from PIL import Image

V4_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v4")
COMP_DIR = V4_DIR / "components"
SRC_DIR = V4_DIR / "source_images"
OUT_TMP = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch")


def make_sheet(paths: list[Path], out_path: Path, title: str, cols: int = 4, cw: int = 560, ch: int = 340) -> None:
    rows = (len(paths) + cols - 1) // cols
    hdr = 48
    sheet = np.full((hdr + rows * ch, cols * cw, 3), (26, 28, 34), dtype=np.uint8)
    cv2.putText(sheet, title, (16, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.78, (240, 244, 250), 2, cv2.LINE_AA)
    for i, p in enumerate(paths):
        r, c = divmod(i, cols)
        x0, y0 = c * cw, hdr + r * ch
        arr = np.array(Image.open(p).convert("RGBA"))
        h, w = arr.shape[:2]
        a = arr[:, :, 3:4].astype(np.float32) / 255.0
        rgb = arr[:, :, :3].astype(np.float32)
        bg = np.full_like(rgb, 242.0)
        comp = np.clip(a * rgb + (1.0 - a) * bg, 0, 255).astype(np.uint8)
        tw, th = cw - 20, ch - 46
        sc = min(tw / w, th / h)
        nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
        rs = cv2.resize(comp, (nw, nh), interpolation=cv2.INTER_AREA)
        ox, oy = x0 + 10 + (tw - nw) // 2, y0 + 8 + (th - nh) // 2
        sheet[oy : oy + nh, ox : ox + nw] = rs
        cv2.putText(sheet, f"{p.name} ({w}x{h})", (x0 + 12, y0 + ch - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (170, 232, 255), 1, cv2.LINE_AA)
        print(f"  {p.name:42s} {w}x{h} alpha0={np.mean(arr[:,:,3]==0)*100:.1f}%")
    Image.fromarray(sheet, mode="RGB").save(str(out_path))
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    print("=== Existing V4 components/ ===")
    make_sheet(sorted(COMP_DIR.glob("*.png")), OUT_TMP / "v4_audit_components.png", "Existing mobile_crane_v4/components/ (16 files)", cols=4, cw=520, ch=300)
    print("\n=== Existing V4 source_images/ ===")
    make_sheet(sorted(SRC_DIR.glob("*.png")), OUT_TMP / "v4_audit_sources.png", "All 9 source_images/ sheets in mobile_crane_v4", cols=3, cw=720, ch=420)
