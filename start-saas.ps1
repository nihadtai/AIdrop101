# ForzaDrop AI Dropshipping SaaS — Local Launcher (FastAPI :8000 + Next.js :3000)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$WebDir = Join-Path $Root "web"

Write-Host "Starting ForzaDrop FastAPI backend on http://localhost:8000 ..." -ForegroundColor Cyan
$backend = Start-Process -FilePath "python" -ArgumentList "-m", "uvicorn", "webapp:app", "--host", "0.0.0.0", "--port", "8000" -WorkingDirectory $Root -PassThru

Write-Host "Starting ForzaDrop Next.js frontend on http://localhost:3000 ..." -ForegroundColor Cyan
$frontend = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory $WebDir -PassThru

Write-Host ""
Write-Host "ForzaDrop SaaS is running:" -ForegroundColor Green
Write-Host "  Frontend (Framer-style): http://localhost:3000"
Write-Host "  Pricing:                 http://localhost:3000/pricing"
Write-Host "  SaaS Workspace:          http://localhost:3000/app"
Write-Host "  FastAPI Docs:            http://localhost:8000/docs"
Write-Host ""
Write-Host "Press Ctrl+C to stop both services." -ForegroundColor Yellow

try {
    Wait-Process -Id $backend.Id, $frontend.Id
} finally {
    if ($backend -and -not $backend.HasExited) { Stop-Process -Id $backend.Id -Force }
    if ($frontend -and -not $frontend.HasExited) { Stop-Process -Id $frontend.Id -Force }
}
