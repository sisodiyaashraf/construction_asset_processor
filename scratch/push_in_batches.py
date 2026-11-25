import json
import os
import subprocess
import sys
import time
from pathlib import Path

def run_cmd(cmd, check=True):
    print(f">> Executing: {cmd}")
    res = subprocess.run(cmd, shell=True, text=True, capture_output=True)
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr:
        print(res.stderr.strip(), file=sys.stderr)
    if check and res.returncode != 0:
        raise RuntimeError(f"Command failed with code {res.returncode}: {cmd}")
    return res

def main():
    root = Path(__file__).resolve().parent.parent
    os.chdir(root)
    plan_file = root / "scratch" / "push_plan.json"
    if not plan_file.exists():
        print(f"Error: Plan file {plan_file} does not exist.")
        sys.exit(1)

    with open(plan_file, "r") as f:
        commits = json.load(f)

    total = len(commits)
    print(f"Starting sequential push of {total} commits to origin/main...\n")

    for idx, (commit_sha, desc) in enumerate(commits, start=1):
        print(f"[{idx}/{total}] Pushing commit {commit_sha[:8]} — {desc}...")
        start_t = time.time()
        retries = 3
        while retries > 0:
            try:
                # Force push if first commit, otherwise fast-forward push
                force_flag = " --force" if idx == 1 else ""
                res = run_cmd(f"git push origin {commit_sha}:refs/heads/main{force_flag}")
                elapsed = time.time() - start_t
                print(f"  [SUCCESS] Finished in {elapsed:.1f}s\n")
                break
            except Exception as e:
                retries -= 1
                print(f"  [WARNING] Push failed: {e}. Retries remaining: {retries}")
                if retries == 0:
                    raise
                time.sleep(5)

    print("\n--- Finalizing upstream tracking ---")
    run_cmd("git push -u origin main")
    print("\n========================================================")
    print(" ALL 15 COMMITS SUCCESSFULLY PUSHED TO GITHUB MAIN!")
    print("========================================================")

if __name__ == "__main__":
    main()
