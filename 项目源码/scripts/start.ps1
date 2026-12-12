param([int]$BackendPort=8018,[int]$FrontendPort=5178)
$ErrorActionPreference='Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
foreach ($port in @($BackendPort,$FrontendPort)) {
    if ($port -lt 1024 -or $port -gt 65535) { throw 'Ports must be between 1024 and 65535.' }
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is occupied. No process was stopped. Close the owning service or choose another port."
    }
}
$python = Join-Path $projectRoot 'backend\.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Run scripts\setup.bat first.' }
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
$nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
$vite = Join-Path $projectRoot 'frontend\node_modules\vite\bin\vite.js'
if (!$npmCommand -and (!$nodeCommand -or !(Test-Path -LiteralPath $vite))) {
    throw 'Install Node.js with npm and run scripts\setup.bat first.'
}
New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot 'logs') | Out-Null
$env:BACKEND_PORT="$BackendPort"
$backend = Start-Process -FilePath $python -ArgumentList @('run.py','--host','127.0.0.1','--port',"$BackendPort") -WorkingDirectory (Join-Path $projectRoot 'backend') -WindowStyle Hidden -PassThru
if ($npmCommand) {
    $npm = $npmCommand.Source
    $frontend = Start-Process -FilePath $env:ComSpec -ArgumentList @('/c',"`"`"$npm`" run dev -- --host 127.0.0.1 --port $FrontendPort`"") -WorkingDirectory (Join-Path $projectRoot 'frontend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $projectRoot 'logs\frontend.log') -RedirectStandardError (Join-Path $projectRoot 'logs\frontend-error.log') -PassThru
} else {
    $frontend = Start-Process -FilePath $nodeCommand.Source -ArgumentList @("`"$vite`"",'--host','127.0.0.1','--port',"$FrontendPort") -WorkingDirectory (Join-Path $projectRoot 'frontend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $projectRoot 'logs\frontend.log') -RedirectStandardError (Join-Path $projectRoot 'logs\frontend-error.log') -PassThru
}
try {
    foreach ($url in @("http://127.0.0.1:$BackendPort/api/v1/time","http://127.0.0.1:$FrontendPort/")) {
        $ready=$false
        for ($i=0;$i -lt 30;$i++) {
            try { $null=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2; $ready=$true; break } catch { Start-Sleep -Milliseconds 500 }
        }
        if (!$ready) { throw "Startup check failed: $url. Check logs." }
    }
    Write-Host "Ready: http://127.0.0.1:$FrontendPort/"
    Write-Host "Started process IDs: backend=$($backend.Id), frontend=$($frontend.Id). No existing processes were terminated."
} catch { Write-Error $_; exit 1 }
