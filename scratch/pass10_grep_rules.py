import re
from pathlib import Path

files = sorted(list(Path("core").glob("*.py")) + list(Path("core/processors").glob("*.py")))
patterns = [
    ("asset_id", re.compile(r"asset_id\s*[=!<>]+|\bid\s*==\s*\d+")),
    ("filename_branch", re.compile(r"(fn_lower|filename|\.lower\(\)).*(if|elif|in\s+\[|==|\bany\b)|(if|elif).*(fn_lower|filename)")),
    ("literal_name", re.compile(r"building_scene|excavation_site|excavater|84bky|7oyv|8j4tw|xq0zz")),
]

print("=== 4a. GREP FOR FILENAME OR ASSET_ID RULES IN CORE & PROCESSORS ===")
for f in files:
    lines = f.read_text(encoding="utf-8", errors="ignore").splitlines()
    for i, line in enumerate(lines, start=1):
        for pname, pat in patterns:
            if pat.search(line):
                print(f"{f}:{i:3d} [{pname:14s}] {line.strip()}")
