from pathlib import Path
import cv2
import numpy as np
from PIL import Image

SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane")
OUT_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v5_study")


def box_sheet(sheet_name: str, out_name: str):
    arr = np.array(Image.open(SRC_DIR / sheet_name).convert("RGBA"))
    al = arr[:, :, 3]
    mask = (al > 15).astype(np.uint8)
    # gentle close so multi-stroke screws don't shatter, wait keep 1px close to preserve gaps
    n, lbl, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    vis = cv2.cvtColor(
        (al[:, :, None].astype(np.float32) / 255.0 * arr[:, :, :3] + (1 - al[:, :, None].astype(np.float32) / 255.0) * 235).astype(np.uint8),
        cv2.COLOR_RGB2BGR,
    )
    boxes = []
    idx = 0
    for i in range(1, n):
        x, y, w, h, area = [int(v) for v in st[i]]
        if area < 400:
            continue
        idx += 1
        boxes.append((idx, x, y, x + w, y + h, w, h, area))
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 0, 220), 2)
        cv2.putText(vis, f"#{idx} {w}x{h}", (x + 2, max(18, y - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 200), 2)
    cv2.imwrite(str(OUT_DIR / out_name), vis)
    print(sheet_name, "items:", len(boxes))
    for b in boxes:
        print(f"  #{b[0]}: [{b[1]}, {b[2]}, {b[3]}, {b[4]}] ({b[5]}x{b[6]}) area={b[7]}")


def main():
    box_sheet("MODULAR OUTRIGGER AND STABILIZER SYSTEM.png", "boxes_outrigger.png")
    box_sheet("COMPLETE WINCH AND HOISTING ASSEMBLY.png", "boxes_winch.png")
    box_sheet("COMPLETE MODULAR CARRIER CHASSIS.png", "boxes_chassis.png")


if __name__ == "__main__":
    main()
