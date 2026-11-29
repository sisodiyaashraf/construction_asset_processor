import os
import subprocess
import sys
from pathlib import Path

def main():
    root = Path(__file__).resolve().parent.parent
    desktop = Path(os.environ.get("USERPROFILE", "C:/Users/sk")) / "Desktop"
    
    icon_path = root / "app" / "assets" / "app_icon.ico"
    target_vbs = root / "Launch_Silent.vbs"
    target_bat = root / "Launch_App.bat"
    
    shortcut_path = desktop / "Construction Asset Processor.lnk"
    
    # PowerShell command to create the Windows Shortcut
    ps_cmd = f"""
    $WshShell = New-Object -ComObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut('{shortcut_path}')
    $Shortcut.TargetPath = '{target_bat}'
    $Shortcut.WorkingDirectory = '{root}'
    $Shortcut.IconLocation = '{icon_path},0'
    $Shortcut.Description = 'Construction Asset Processor - 2D Game Asset Pipeline Workstation'
    $Shortcut.Save()
    """
    
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    if res.returncode == 0 and shortcut_path.exists():
        print(f"SUCCESS: Desktop shortcut created at {shortcut_path}")
        print(f"  Target: {target_bat}")
        print(f"  Icon:   {icon_path}")
    else:
        print(f"FAILED to create shortcut: {res.stderr}")
        sys.exit(1)

if __name__ == "__main__":
    main()
