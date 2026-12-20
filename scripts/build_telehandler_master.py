import hashlib
import os
from collections import deque
from PIL import Image

SRC_JPG = r"C:\Users\sk\.gemini\antigravity\brain\1f765353-5eba-4020-85b8-54bc34eab778\telehandler_master_raw_1797400601489.jpg"
OUT_ROOT = r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\telehandler"

SUBDIRS = [
    "masters", "body", "cabin", "wheels", "mudguards",
    "boom", "hydraulics", "attachments", "details", "metadata", "previews"
]

def remove_white_bg_floodfill(im: Image.Image, white_thresh: int = 244, halo_thresh: int = 225) -> Image.Image:
    """Exterior flood-fill background removal + anti-aliased fringe decontamination.
    Preserves all interior light-colored features (glass reflections, headlights, highlights)."""
    rgba = im.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()

    visited = bytearray(w * h)
    q = deque()

    def is_bg_pixel(x, y):
        r, g, b, _ = px[x, y]
        return r >= white_thresh and g >= white_thresh and b >= white_thresh

    for x in range(w):
        for y in (0, h - 1):
            idx = y * w + x
            if not visited[idx] and is_bg_pixel(x, y):
                visited[idx] = 1
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            idx = y * w + x
            if not visited[idx] and is_bg_pixel(x, y):
                visited[idx] = 1
                q.append((x, y))

    while q:
        x, y = q.popleft()
        px[x, y] = (0, 0, 0, 0)
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                idx = ny * w + nx
                if not visited[idx] and is_bg_pixel(nx, ny):
                    visited[idx] = 1
                    q.append((nx, ny))

    # 2-pass perimeter anti-alias fringe softening against white background
    # Only pixels touching visited background are decontaminated
    fringe = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if visited[y * w + x]:
                continue
            if (visited[(y - 1) * w + x] or visited[(y + 1) * w + x] or
                    visited[y * w + (x - 1)] or visited[y * w + (x + 1)]):
                r, g, b, a = px[x, y]
                lum = (r + g + b) / 3.0
                if lum >= halo_thresh:
                    # Semi-transparent edge feather + color decontamination away from white
                    alpha_f = max(0.0, min(1.0, (252.0 - lum) / float(252.0 - 170.0)))
                    na = int(round(alpha_f * 255))
                    if na < 16:
                        px[x, y] = (0, 0, 0, 0)
                    else:
                        # Un-premultiply assuming white backdrop
                        nr = max(0, min(255, int(round((r - (1.0 - alpha_f) * 255.0) / alpha_f))))
                        ng = max(0, min(255, int(round((g - (1.0 - alpha_f) * 255.0) / alpha_f))))
                        nb = max(0, min(255, int(round((b - (1.0 - alpha_f) * 255.0) / alpha_f))))
                        px[x, y] = (nr, ng, nb, na)
    return rgba

def main():
    for d in SUBDIRS:
        os.makedirs(os.path.join(OUT_ROOT, d), exist_ok=True)

    im = Image.open(SRC_JPG)
    print(f"Loaded raw master: {im.size}, mode={im.mode}")
    rgba = remove_white_bg_floodfill(im)
    bbox = rgba.getbbox()
    print(f"Master alpha bbox: {bbox}")

    master_out = os.path.join(OUT_ROOT, "masters", "telehandler_master_reference.png")
    rgba.save(master_out, "PNG", optimize=True)
    print(f"Saved: {master_out} ({os.path.getsize(master_out)} bytes)")

    # Copy approved wheel sprites untouched into wheels/
    import shutil
    for wname in ("telehandler_wheel_movement_cutout_01.png", "telehandler_wheel_movement_cutout_02.png"):
        src_w = os.path.join(OUT_ROOT, "cutouts", wname)
        dst_w = os.path.join(OUT_ROOT, "wheels", wname)
        shutil.copy2(src_w, dst_w)
        h1 = hashlib.sha256(open(src_w, "rb").read()).hexdigest()
        h2 = hashlib.sha256(open(dst_w, "rb").read()).hexdigest()
        assert h1 == h2, f"Wheel copy mismatch: {wname}"
        wi = Image.open(dst_w)
        print(f"Preserved wheel {wname}: {wi.size} mode={wi.mode} sha256={h2}")

if __name__ == "__main__":
    main()
