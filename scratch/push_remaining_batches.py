import subprocess
import sys
import time

commits = [
    ("80f5bd3", "Catalog Assets Batch 8/12"),
    ("236610f", "Catalog Assets Batch 9/12"),
    ("33ba7a2", "Catalog Assets Batch 10/12"),
    ("216f812", "Catalog Assets Batch 11/12"),
    ("3949a69", "Catalog Assets Batch 12/12"),
    ("bcc1ed5", "Configuration & scripts"),
    ("a0101f0", "SQLite Database"),
    ("99017a8", "Application Architecture & UI Views"),
    ("53fee53", "Core Processing Engines & Pipeline"),
    ("617fbb3", "Validation Reports & Audit Artifacts"),
]

total = len(commits)
print(f"Resuming sequential push of {total} remaining commits to origin/main...\n", flush=True)

for idx, (sha, desc) in enumerate(commits, start=1):
    print(f"[{idx}/{total}] Pushing {sha} ({desc})...", flush=True)
    start_t = time.time()
    retries = 3
    success = False
    while retries > 0:
        res = subprocess.run(
            f"git push origin {sha}:refs/heads/main",
            shell=True,
            capture_output=True,
            text=True
        )
        if res.returncode == 0:
            elapsed = time.time() - start_t
            print(f"  -> SUCCESS ({elapsed:.1f}s)", flush=True)
            success = True
            break
        else:
            retries -= 1
            print(f"  -> Failed (rc={res.returncode}): {res.stderr.strip()}", flush=True)
            if retries > 0:
                print(f"  -> Retrying in 5 seconds ({retries} retries left)...", flush=True)
                time.sleep(5)
            else:
                print(f"ERROR: Failed to push commit {sha}", flush=True)
                sys.exit(1)

print("\nSetting upstream tracking...", flush=True)
subprocess.run("git push -u origin main", shell=True, check=True)
print("\nALL REMAINING COMMITS PUSHED SUCCESSFULLY!", flush=True)
