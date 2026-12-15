# Read-only MT5 market-data recording for XAUUSD (Phase 1). Sends no orders and contacts no server other than your MT5 terminal.
# Usage:  .\record_windows.ps1            (30 days of ticks, 365 days of M1 bars)
#         .\record_windows.ps1 -TickDays 60 -M1Days 730
param([int]$TickDays = 30, [int]$M1Days = 365)
$ErrorActionPreference = "Stop"
if ($env:OS -ne "Windows_NT") { throw "This recorder requires Windows (the MetaTrader5 package is Windows only)." }
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Python Launcher py.exe not found. Run .\setup_windows.ps1 first." }
if (-not (Get-Process -Name terminal64,terminal -ErrorAction SilentlyContinue)) {
  throw "MetaTrader 5 is not running. Open MT5, log into your Exness DEMO account, then run this script again."
}
if (-not $env:SYMBOL_SUFFIX) { $env:SYMBOL_SUFFIX = [Environment]::GetEnvironmentVariable("SYMBOL_SUFFIX", "User") }

$day = (Get-Date).ToUniversalTime().DayOfWeek
if ($day -eq "Saturday" -or $day -eq "Sunday") {
  Write-Host "Note: gold is closed at the weekend, so the server-clock offset cannot be measured now." -ForegroundColor Yellow
  Write-Host "The history is still recorded, but the UTC columns will be empty. Run again on a weekday for the offset." -ForegroundColor Yellow
}
Write-Host "Recording XAUUSD market data (read only, no orders)..." -ForegroundColor Cyan
& py .\record_market_data.py --tick-days $TickDays --m1-days $M1Days --out mt5_data
if ($LASTEXITCODE -ne 0) { throw "Recorder exited with code $LASTEXITCODE." }
Write-Host "Done. Open the newest folder under mt5_data and send manifest.json. Keep the .csv.gz files." -ForegroundColor Green
