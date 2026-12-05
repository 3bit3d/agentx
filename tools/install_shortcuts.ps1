# Creates "AgentX" shortcuts on the desktop and in the Start menu. Each one starts the AgentX server in the
# background if it is not running, then opens AgentX in its own app window (tools/agentx_launcher.py).
#   powershell -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1            desktop + Start menu
#   powershell -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1 -Startup   also start the server with Windows
#   powershell -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1 -Remove    remove all of them
param([switch]$Startup, [switch]$Remove)

$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$launcher = Join-Path $root "tools\agentx_launcher.py"
$icon = Join-Path $root "assets\agentx.ico"
$shell = New-Object -ComObject WScript.Shell

$places = @{
  desktop = Join-Path ([Environment]::GetFolderPath("Desktop")) "AgentX.lnk"
  start   = Join-Path ([Environment]::GetFolderPath("Programs")) "AgentX.lnk"
  startup = Join-Path ([Environment]::GetFolderPath("Startup")) "AgentX (server).lnk"
}

if ($Remove) {
  foreach ($p in $places.Values) { if (Test-Path $p) { Remove-Item $p; Write-Output "removed $p" } }
  exit 0
}
if (-not (Test-Path $pythonw)) { Write-Error "Run start.bat once first (it creates .venv)."; exit 1 }

function New-Shortcut($path, $arguments, $description) {
  $s = $shell.CreateShortcut($path)
  $s.TargetPath = $pythonw
  $s.Arguments = "`"$launcher`" $arguments".Trim()
  $s.WorkingDirectory = $root
  $s.IconLocation = "$icon,0"
  $s.Description = $description
  $s.Save()
  Write-Output "created $path"
}

New-Shortcut $places.desktop "" "Open AgentX"
New-Shortcut $places.start "" "Open AgentX"
if ($Startup) { New-Shortcut $places.startup "--no-open" "Start the AgentX server when Windows starts" }
