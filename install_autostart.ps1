# Registriert LocalCloud im Windows-11-Autostart (läuft unsichtbar im Hintergrund, sobald du dich anmeldest)
$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonW = Join-Path $ProjectDir ".venv\Scripts\pythonw.exe"
$ServerPy = Join-Path $ProjectDir "server.py"

if (-not (Test-Path $PythonW)) {
    Write-Host "Bitte starte zuerst einmalig 'start_windows.bat', damit die Python-Umgebung eingerichtet wird." -ForegroundColor Yellow
    exit 1
}

$StartupFolder = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupFolder "LocalCloud.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonW
$Shortcut.Arguments = "`"$ServerPy`""
$Shortcut.WorkingDirectory = $ProjectDir
$Shortcut.Description = "LocalCloud Private Cloud Server"
$Shortcut.Save()

Write-Host "LocalCloud wurde erfolgreich zum Windows-Autostart hinzugefuegt!" -ForegroundColor Green
Write-Host "Verknuepfung: $ShortcutPath"
Write-Host "Startet ab sofort automatisch mit Windows und endet, wenn der PC ausgeschaltet wird."
