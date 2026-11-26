# Entfernt LocalCloud aus dem Windows-11-Autostart
$StartupFolder = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupFolder "LocalCloud.lnk"

if (Test-Path $ShortcutPath) {
    Remove-Item $ShortcutPath -Force
    Write-Host "LocalCloud wurde aus dem Windows-Autostart entfernt." -ForegroundColor Green
} else {
    Write-Host "Keine Autostart-Verknuepfung gefunden." -ForegroundColor Yellow
}
