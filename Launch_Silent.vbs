Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")
strPath = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = strPath
pyExe = strPath & "\.venv312\Scripts\pythonw.exe"
If Not fso.FileExists(pyExe) Then pyExe = strPath & "\.venv\Scripts\pythonw.exe"
WshShell.Run """" & pyExe & """ """ & strPath & "\main.py""", 1, False
