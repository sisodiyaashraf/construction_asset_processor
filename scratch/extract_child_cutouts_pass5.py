import sys
import sqlite3
import json
import cv2
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.database import db

def main():
    parent_ids = [52, 53, 55, 10]
    out_dir = Path("reports/validation")
    out_dir.mkdir(parents=True, exist_ok=True)

    with db.get_connection() as conn:
        cur = conn.cursor()
        for pid in parent_ids:
            cur.execute("""
                SELECT id, filename, current_path, width, height, filter_verdict, pipeline_confidence, metadata_json
                FROM assets
                WHERE parent_asset_id = ?
                ORDER BY id ASC;
            """, (pid,))
            rows = cur.fetchall()
            print(f"\n==========================================")
            print(f"Parent Asset #{pid}: Total Child Cutouts = {len(rows)}")
            print(f"==========================================")
            print(f"{'Idx':3s} | {'ID':4s} | {'Dimensions':12s} | {'Solidity':8s} | {'Fill':6s} | {'AlphaPur':8s} | {'Sharpness':9s} | {'Conf':5s} | {'Verdict':12s} | {'Filename':30s}")
            print("-" * 115)

            child_imgs = []
            for idx, r in enumerate(rows, start=1):
                cid = r["id"]
                fn = r["filename"]
                cp = r["current_path"]
                cw = r["width"]
                ch = r["height"]
                v = r["filter_verdict"]
                conf = r["pipeline_confidence"]
                meta = json.loads(r["metadata_json"]) if r["metadata_json"] else {}

                sol = meta.get("solidity", 0.0)
                fill = meta.get("fill_ratio", 0.0)
                alpha_pur = meta.get("alpha_purity", 0.0)
                sharp = meta.get("sharpness", 0.0)

                print(f"{idx:3d} | #{cid:3d} | {cw:4d}x{ch:4d} px  | {sol:8.2f} | {fill:6.2f} | {alpha_pur:8.2f} | {sharp:9.1f} | {conf:5.1f} | {v:12s} | {fn[:30]:30s}")

                # Load for contact sheet
                if cp and Path(cp).exists():
                    img = cv2.imread(str(cp), cv2.IMREAD_UNCHANGED)
                    if img is not None:
                        # Convert to 4-channel if needed
                        if len(img.shape) == 2:
                            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
                        elif len(img.shape) == 3 and img.shape[2] == 3:
                            img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
                        child_imgs.append((idx, fn, img, v, conf))

            # Build contact sheet
            if child_imgs:
                cell_w, cell_h = 240, 240
                cols = 4
                rows_count = (len(child_imgs) + cols - 1) // cols
                sheet = np.full((rows_count * cell_h, cols * cell_w, 4), [235, 235, 235, 255], dtype=np.uint8)

                for i, (c_idx, c_fn, c_img, c_v, c_conf) in enumerate(child_imgs):
                    r_i = i // cols
                    c_i = i % cols
                    y_off = r_i * cell_h
                    x_off = c_i * cell_w

                    # Resize preserving aspect ratio
                    ih, iw = c_img.shape[:2]
                    scale = min((cell_w - 40) / float(iw), (cell_h - 60) / float(ih))
                    nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
                    resized = cv2.resize(c_img, (nw, nh))

                    py = y_off + 35 + (cell_h - 60 - nh) // 2
                    px = x_off + (cell_w - nw) // 2

                    # Paste with alpha
                    if resized.shape[2] == 4:
                        alpha_c = resized[:, :, 3] / 255.0
                        for c in range(3):
                            sheet[py:py+nh, px:px+nw, c] = (
                                resized[:, :, c] * alpha_c + sheet[py:py+nh, px:px+nw, c] * (1.0 - alpha_c)
                            ).astype(np.uint8)
                    else:
                        sheet[py:py+nh, px:px+nw, :3] = resized[:, :, :3]

                    # Label
                    color = (0, 160, 0) if c_v == "GAME_READY" else (0, 0, 200)
                    cv2.putText(sheet, f"#{c_idx:02d}: {c_v} ({c_conf:.0f}%)", (x_off + 10, y_off + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)
                    cv2.putText(sheet, f"{iw}x{ih}px", (x_off + 10, y_off + cell_h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (80, 80, 80), 1)

                sheet_path = out_dir / f"contact_sheet_pass5_parent_{pid}.png"
                cv2.imwrite(str(sheet_path), sheet)
                print(f"\nSaved contact sheet for parent #{pid} to {sheet_path}")

if __name__ == "__main__":
    main()
