param(
    [string]$Code = "bili2026",
    [int]$Port = 8765
)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$cf = Join-Path $root "bin\cloudflared.exe"
$log = Join-Path $root "tunnel.log"

if (-not (Test-Path $cf)) {
    Write-Host "缺少 bin\cloudflared.exe，请先下载 cloudflared" -ForegroundColor Red
    exit 1
}

$env:BILI_ACCESS_CODE = $Code

$conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($conn) {
    Stop-Process -Id $conn.OwningProcess -Force
    Start-Sleep -Seconds 2
}

Start-Process python -ArgumentList "server.py" -WorkingDirectory $root -WindowStyle Hidden
Start-Sleep -Seconds 3

if (Test-Path $log) { Remove-Item $log -Force }
$proc = Start-Process $cf -ArgumentList "tunnel", "--url", "http://127.0.0.1:$Port", "--no-autoupdate" -RedirectStandardError $log -PassThru -WindowStyle Hidden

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
    Write-Host "分享链接（发给朋友即可）:" -ForegroundColor Green
    Write-Host "$url/?code=$Code" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "访问码: $Code" -ForegroundColor Yellow
    Write-Host "按 Ctrl+C 结束分享（关闭后链接失效）"
} else {
    Write-Host "未能获取公网地址，请查看 tunnel.log" -ForegroundColor Red
}

$proc.WaitForExit()
