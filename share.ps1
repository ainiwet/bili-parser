param(
    [string]$Code = "bili2026",
    [int]$Port = 8765
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$cf = Join-Path $root "bin\cloudflared.exe"
$log = Join-Path $root "tunnel.log"

if (-not (Test-Path $cf)) {
    Write-Host "Missing bin\cloudflared.exe" -ForegroundColor Red
    exit 1
}

$env:BILI_ACCESS_CODE = $Code

$conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($conn) {
    Stop-Process -Id $conn.OwningProcess -Force
    Start-Sleep -Seconds 2
}

$server = Start-Process python -ArgumentList "server.py" -WorkingDirectory $root -WindowStyle Hidden -PassThru
Start-Sleep -Seconds 3

if (Test-Path $log) { Remove-Item $log -Force }
$proc = Start-Process $cf -ArgumentList "tunnel", "--url", "http://127.0.0.1:$Port", "--no-autoupdate", "--edge-ip-version", "4" -RedirectStandardError $log -PassThru -WindowStyle Hidden

$url = ""
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Path $log) {
        $hit = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
        if ($hit) { $url = $hit.Matches.Value; break }
    }
}

if ($url) {
    Write-Host ""
    Write-Host "Share URL:" -ForegroundColor Green
    Write-Host "$url/?code=$Code" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Access code: $Code" -ForegroundColor Yellow
    Write-Host "Press Ctrl+C to stop sharing (link becomes invalid)."
} else {
    Write-Host "Failed to get public URL, see tunnel.log" -ForegroundColor Red
}

$proc.WaitForExit()
