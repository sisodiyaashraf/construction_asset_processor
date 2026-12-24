import hashlib
import pathlib
import sqlite3
from PIL import Image

src = pathlib.Path(r"C:\Users\sk\Downloads\construction vehicle\Cement Mixer Truck.png")
raw = src.read_bytes()
sha = hashlib.sha256(raw).hexdigest()
with Image.open(src) as im:
    print(f"SRC: path={src}")
    print(f"SRC: size={im.size} mode={im.mode} bytes={len(raw)} sha256={sha}")

db = pathlib.Path("data/assets.db")
if db.exists():
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    by_hash = conn.execute(
        "SELECT id, filename, original_path, current_path, processed_path, width, height, color_mode, filter_verdict "
        "FROM assets WHERE file_hash = ?",
        (sha,),
    ).fetchall()
    print("DB_BY_HASH:", len(by_hash))
    for r in by_hash:
        print(" ", r)

    by_name = conn.execute(
        "SELECT id, filename, original_path, current_path, processed_path, width, height, color_mode, filter_verdict "
        "FROM assets WHERE lower(coalesce(filename,'')) LIKE '%mixer%' "
        "OR lower(coalesce(filename,'')) LIKE '%cement%' "
        "OR lower(coalesce(object_name,'')) LIKE '%mixer%' "
        "OR lower(coalesce(original_path,'')) LIKE '%mixer%' "
        "OR lower(coalesce(original_path,'')) LIKE '%cement%'"
    ).fetchall()
    print("DB_BY_NAME:", len(by_name))
    for r in by_name:
        print(" ", r)
else:
    print("DB not found")
