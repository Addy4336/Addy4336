# One-shot setup for Windows: installs tools, runs tests, connects to the TV, runs the probe,
# registers the MCP server with Claude Code. Safe to re-run.
#
#   powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1 [-TvIp 192.168.31.50] [-Voice]
#
# The only things it cannot do for you: turn on "Network debugging" on the TV, and tap
# "Allow" on the TV the first time adb connects.
param([string]$TvIp, [switch]$Voice)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Have($c) { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Ensure($cmd, $id) {
    if (Have $cmd) { return }
    Write-Host "Installing $id ..." -ForegroundColor Cyan
    winget install --id $id -e --accept-source-agreements --accept-package-agreements
    Refresh-Path
    if (-not (Have $cmd)) { throw "'$cmd' still not found after installing $id. Open a NEW PowerShell window and re-run this script." }
}
function Step($t) { Write-Host "`n=== $t ===" -ForegroundColor Green }

Step "1/6 Tools"
Ensure git "Git.Git"
Ensure uv "astral-sh.uv"
Ensure adb "Google.PlatformTools"

Step "2/6 Python environment"
if ($Voice) { uv sync --extra voice } else { uv sync }
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

Step "3/6 Tests (no TV needed)"
uv run pytest -q
if ($LASTEXITCODE -ne 0) { throw "tests failed - copy the output above and send it to Claude" }

Step "4/6 Config"
if (-not (Test-Path config.yaml)) {
    if (-not $TvIp) { $TvIp = Read-Host "TV IP address (TV: Settings > Network > your Wi-Fi > IP address)" }
    (Get-Content config.example.yaml) -replace '192\.168\.31\.50:5555', "${TvIp}:5555" | Set-Content config.yaml -Encoding ascii
    Write-Host "Wrote config.yaml"
}
if (-not (Test-Path library.yaml)) { Copy-Item library.example.yaml library.yaml }
$addr = (uv run python -c "from tvmcp.config import load; print(load('config.yaml').addr)").Trim()

Step "5/6 Connect to the TV at $addr"
Write-Host "On the TV: Settings > System > About > tap Build 7x > Developer options > Network debugging ON." -ForegroundColor Yellow
Write-Host "Then tap ALLOW on the TV (tick 'Always allow') when asked." -ForegroundColor Yellow
$ok = $false
for ($i = 0; $i -lt 24 -and -not $ok; $i++) {
    cmd /c "adb connect $addr >nul 2>&1"
    $state = (cmd /c "adb -s $addr get-state 2>&1").Trim()
    if ($state -eq "device") { $ok = $true } else { Write-Host "  waiting for the TV ($state) ..."; Start-Sleep 5 }
}
if (-not $ok) { throw "Could not reach the TV at $addr. Check the IP, that Network debugging is on, and that laptop and TV share Wi-Fi. Then re-run." }
Write-Host "Connected." -ForegroundColor Green
uv run tv-mcp probe --config config.yaml | Out-Null
Write-Host "Probe saved to $PWD\probe-report.json  <- send this file's contents to Claude" -ForegroundColor Cyan

Step "6/6 Register with Claude Code"
if (Have claude) {
    cmd /c "claude mcp remove tv >nul 2>&1"
    claude mcp add tv -- uv run --project "$PWD" tv-mcp serve --config "$PWD\config.yaml"
    Write-Host "Registered. Open Claude Code and try: 'what is the TV status?'" -ForegroundColor Green
} else {
    Write-Host "Claude Code CLI not found; skipping. Register manually later (see README)." -ForegroundColor Yellow
}

if ($Voice) {
    Step "Voice extras"
    Ensure ollama "Ollama.Ollama"
    ollama pull qwen2.5:7b-instruct
    uv run tv-mcp voice --dry-run --config config.yaml
}
Write-Host "`nDone." -ForegroundColor Green
