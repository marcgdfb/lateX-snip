' Silent Windows launcher for lateX-snip (no console window).
Option Explicit

Dim fso, shell, scriptDir, repoDir, pythonw, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
repoDir = fso.GetParentFolderName(scriptDir)
pythonw = repoDir & "\.venv\Scripts\pythonw.exe"

shell.CurrentDirectory = repoDir

If fso.FileExists(pythonw) Then
    cmd = """" & pythonw & """ -m latex_snip.app"
Else
    cmd = "uv run --project """ & repoDir & """ latex-snip-gui"
End If

' 0 = hidden window, False = do not wait for exit
shell.Run cmd, 0, False
