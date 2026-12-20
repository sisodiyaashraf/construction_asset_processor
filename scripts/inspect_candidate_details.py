import os
from PIL import Image

FLUTTER_ASSETS_DIR = r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets"

files_to_check = [
    "Gemini_Generated_Image_d3kk1od3kk1od3kk_item_04_trimmed.png",
    "Gemini_Generated_Image_bp9f73bp9f73bp9f_item_02_trimmed_07.png",
    "Gemini_Generated_Image_bp9f73bp9f73bp9f_item_07_trimmed_07.png",
    "Gemini_Generated_Image_gwvbjogwvbjogwvb_item_01_trimmed_08.png",
    "Gemini_Generated_Image_d7vb5rd7vb5rd7vb_item_04_trimmed_15.png",
    "gg_item_05_trimmed.png",
]

for f in files_to_check:
    path = os.path.join(FLUTTER_ASSETS_DIR, "images", "objects", f)
    if os.path.exists(path):
        with Image.open(path) as img:
            w, h = img.size
            bbox = img.getbbox()
            print(f"File: {f}")
            print(f"  Size: {w}x{h}, BBox: {bbox}, Mode: {img.mode}")
