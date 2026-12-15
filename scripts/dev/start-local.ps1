# Start the whole HCIS locally without Docker (same as PyCharm's "HCIS: Run all").
# Usage (from the repository root):  powershell -ExecutionPolicy Bypass -File scripts\dev\start-local.ps1
# Stop: close the opened windows; stop the database with: .local\pg-runtime\bin\pg_ctl stop -D .local\pgdata
$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$py = Join-Path $root '.venv\Scripts\python.exe'
$run = Join-Path $root 'scripts\dev\run.py'

& $py $run db
& $py $run migrate-seed

foreach ($svc in 'backend', 'cdss', 'hl7-listener', 'hl7-gateway') {
    Start-Process powershell -ArgumentList '-NoExit', '-Command', "& '$py' '$run' $svc" -WorkingDirectory $root
}
Start-Process powershell -ArgumentList '-NoExit', '-Command', 'npm run dev' -WorkingDirectory (Join-Path $root 'frontend')
Start-Process powershell -ArgumentList '-NoExit', '-Command', 'npm run dev' -WorkingDirectory (Join-Path $root 'emr-client')

Start-Sleep -Seconds 15
& $py $run check
Write-Host 'Open http://localhost:5173 (demo accounts: see README section 7).'
