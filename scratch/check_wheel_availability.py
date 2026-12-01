import sys, os, platform
import urllib.request, json

print(f"Python Version: {platform.python_version()}")
print(f"Platform: {platform.platform()}")
print(f"Executable: {sys.executable}")

# Check packages
packages = ["PySide6", "opencv-python", "numpy", "scikit-image", "onnxruntime", "torch", "rapidocr-onnxruntime"]

py_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
print(f"Looking for wheels matching tag: {py_tag}-win_amd64\n")

for pkg in packages:
    url = f"https://pypi.org/pypi/{pkg}/json"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            releases = data.get("releases", {})
            latest_version = data.get("info", {}).get("version")
            files = releases.get(latest_version, [])
            
            # Check if any wheel has py_tag or abi3 or any
            matching_wheels = []
            for f in files:
                fname = f.get("filename", "")
                if fname.endswith(".whl"):
                    if "win_amd64" in fname:
                        if py_tag in fname or "abi3" in fname or "py3-none" in fname:
                            matching_wheels.append((fname, f.get("size", 0)))
                            
            if matching_wheels:
                print(f"Package: {pkg:<18} | LATEST: {latest_version:<10} | Wheel AVAILABLE ({len(matching_wheels)} wheels)")
                for w, sz in matching_wheels[:2]:
                    print(f"    - {w} ({sz / (1024*1024):.1f} MB)")
            else:
                # Check all releases for any wheel matching cp315
                found_older = False
                for ver, ver_files in releases.items():
                    for f in ver_files:
                        fname = f.get("filename", "")
                        if "win_amd64" in fname and (py_tag in fname):
                            found_older = True
                            print(f"Package: {pkg:<18} | Older version {ver} has wheel: {fname}")
                            break
                    if found_older:
                        break
                if not found_older:
                    print(f"Package: {pkg:<18} | LATEST: {latest_version:<10} | NO pre-built wheel for {py_tag}-win_amd64 on PyPI")
    except Exception as e:
        print(f"Package: {pkg:<18} | Error checking PyPI: {e}")
