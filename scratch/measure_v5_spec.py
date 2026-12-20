import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

REF_PATH = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full Mobile Crane for refernce.png")
OUT_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v5_study")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def fit_circle_kasa(pts: np.ndarray):
    # pts shape (N, 2)
    x = pts[:, 0]
    y = pts[:, 1]
    A = np.column_stack([2 * x, 2 * y, np.ones(len(x))])
    b = x * x + y * y
    c, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = c[0], c[1]
    r = float(np.sqrt(max(0.0, c[2] + cx * cx + cy * cy)))
    return float(cx), float(cy), r


def main() -> None:
    rgba = np.array(Image.open(REF_PATH).convert("RGBA"), dtype=np.uint8)
    al = rgba[:, :, 3]
    rgb = rgba[:, :, :3]

    # 1. Inspect the 5 wheels accurately by scanning rows y=1215..1435 around the 5 blob X ranges
    blob_ranges = [(470, 745), (738, 1012), (1212, 1485), (1480, 1752), (1910, 2182)]
    wheel_specs = []
    for idx, (x0, x1) in enumerate(blob_ranges, 1):
        # Measure outer silhouette widths for y in [1295..1435] (unoccluded lower & mid sides of tyre)
        pts = []
        y_top_vis = None
        for yy in range(1180, 1438):
            # Look within +/-132 px of expected center
            cx_mid = 0.5 * (x0 + x1)
            xl = int(cx_mid - 132)
            xr = int(cx_mid + 132)
            # Only use rows where left and right edges are free tyre (below arch skirt y >= 1315)
            row = al[yy, xl:xr] > 180
            xs_r = np.where(row)[0]
            if len(xs_r) > 50 and yy >= 1315 and yy <= 1425:
                pts.append([xl + xs_r[0], yy])
                pts.append([xl + xs_r[-1], yy])
        pts_arr = np.array(pts, dtype=np.float64)
        cx, cy, r = fit_circle_kasa(pts_arr)
        # Verify top & bottom of fitted circle
        x_int_min = int(round(cx - r))
        x_int_max = int(round(cx + r))
        # Direct width at y = int(round(cy))
        mid_row = np.where(al[int(round(cy)), x0:x1] > 180)[0]
        # Direct lowest opaque pixel
        low_ys = np.where(al[1400:1445, x_int_min + 20 : x_int_max - 20] > 128)[0]
        y_bot = int(1400 + low_ys.max()) + 1 if len(low_ys) else None
        # Check highest tyre pixel in center column
        top_ys = np.where(al[1175:1240, int(round(cx)) - 10 : int(round(cx)) + 10] > 128)[0]
        y_top = int(1175 + top_ys.min()) if len(top_ys) else None
        wheel_specs.append({
            "axle": idx,
            "cx": round(cx, 2),
            "cy": round(cy, 2),
            "radius": round(r, 2),
            "diameter": round(2 * r, 2),
            "y_bot_alpha": y_bot,
            "y_top_center": y_top,
        })

    # 2. Measure major subassemblies cleanly by isolating cleaned foreground (excluding BR sparkle x>2520, y>1345)
    clean_mask = (al > 10).copy()
    clean_mask[1345:, 2520:] = False

    def box_in(x0, y0, x1, y1):
        sub = clean_mask[y0:y1, x0:x1]
        ys, xs = np.where(sub)
        if not len(xs):
            return None
        return [int(x0 + xs.min()), int(y0 + ys.min()), int(x0 + xs.max()) + 1, int(y0 + ys.max()) + 1]

    # Measure boom centerline angle along straight main orange boom (x in 520..1850, y in 250..760)
    # Yellow/orange hue pixels inside boom region
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    orange = (hsv[:, :, 0] >= 10) & (hsv[:, :, 0] <= 26) & (hsv[:, :, 1] > 100) & clean_mask
    boom_top_pts = []
    boom_bot_pts = []
    for xx in range(600, 1780, 10):
        ys_col = np.where(orange[250:730, xx])[0]
        if len(ys_col) > 20:
            boom_top_pts.append([xx, 250 + ys_col.min()])
            boom_bot_pts.append([xx, 250 + ys_col.max()])
    bt = np.array(boom_top_pts, dtype=np.float64)
    bb = np.array(boom_bot_pts, dtype=np.float64)
    slope_t, int_t = np.polyfit(bt[:, 0], bt[:, 1], 1)
    slope_b, int_b = np.polyfit(bb[:, 0], bb[:, 1], 1)
    ang_top = float(-np.degrees(np.arctan(slope_t)))
    ang_bot = float(-np.degrees(np.arctan(slope_b)))

    # Crop BR sparkle region (4x zoom) and inspect alpha
    br_crop = rgba[1340:1460, 2515:2635]
    br_vis = cv2.resize(
        cv2.cvtColor(
            (br_crop[:, :, 3:4].astype(np.float32) / 255.0 * br_crop[:, :, :3] + (1.0 - br_crop[:, :, 3:4].astype(np.float32) / 255.0) * np.array([30, 35, 45])).astype(np.uint8),
            cv2.COLOR_RGB2BGR,
        ),
        (480, 480),
        interpolation=cv2.INTER_NEAREST,
    )
    cv2.imwrite(str(OUT_DIR / "ref_br_sparkle_4x.png"), br_crop_vis := br_vis)

    # Save 5-wheel crop montage so we visually inspect all 5 tyres & arches
    w_strip = np.full((300, 300 * 5, 3), 240, dtype=np.uint8)
    for i, ws in enumerate(wheel_specs):
        cx, cy = int(round(ws["cx"])), int(round(ws["cy"]))
        sub = rgba[cy - 150 : cy + 150, cx - 150 : cx + 150]
        sa = sub[:, :, 3:4].astype(np.float32) / 255.0
        comp = (sa * sub[:, :, :3] + (1.0 - sa) * 240).astype(np.uint8)
        cv2.circle(comp, (150, 150), int(round(ws["radius"])), (0, 200, 0), 1)
        w_strip[:, i * 300 : (i + 1) * 300] = cv2.cvtColor(comp, cv2.COLOR_RGB2BGR)
    cv2.imwrite(str(OUT_DIR / "ref_5_wheels_check.png"), w_strip)

    spec = {
        "overall_clean_bbox": box_in(0, 0, 2688, 1512),
        "wheels": wheel_specs,
        "axle_spacings_px": [round(wheel_specs[i + 1]["cx"] - wheel_specs[i]["cx"], 2) for i in range(4)],
        "chassis_lower_bbox": box_in(185, 1025, 2500, 1440),
        "driver_cabin_bbox": box_in(2130, 895, 2490, 1380),
        "slewing_ring_bbox": box_in(745, 1025, 1135, 1072),
        "upper_deck_counterweight_bbox": box_in(158, 650, 1340, 1035),
        "upper_operator_cab_bbox": box_in(975, 695, 1335, 1010),
        "hook_block_bbox": box_in(2410, 505, 2555, 810),
        "boom_head_bbox": box_in(2350, 75, 2560, 380),
        "boom_angle_top_ccw_deg": round(ang_top, 3),
        "boom_angle_bot_ccw_deg": round(ang_bot, 3),
    }
    (OUT_DIR / "v5_reference_specification.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    print(json.dumps(spec, indent=2))


if __name__ == "__main__":
    main()
