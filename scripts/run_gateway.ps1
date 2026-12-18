$ErrorActionPreference = 'Stop'

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$env:PYTHONIOENCODING = 'utf-8'
$env:SITEFORGE_ROOT = $repositoryRoot
$env:PYTHON_BACKEND_URL = 'http://127.0.0.1:5001'
$env:TRUSTED_PROXY_IPS = '127.0.0.1'

$gatewayProject = Join-Path $repositoryRoot 'dotnet\SiteForge.Gateway\SiteForge.Gateway.csproj'
Write-Host "Building ASP.NET Core gateway..."
dotnet build $gatewayProject --configuration Release
if ($LASTEXITCODE -ne 0) {
    throw "Gateway build failed with exit code $LASTEXITCODE."
}

$gatewayAssembly = Join-Path $repositoryRoot 'dotnet\SiteForge.Gateway\bin\Release\net11.0\SiteForge.Gateway.dll'
$gatewayProcess = Start-Process `
    -FilePath 'dotnet' `
    -ArgumentList @($gatewayAssembly, '--urls=http://0.0.0.0:5000') `
    -WorkingDirectory $repositoryRoot `
    -NoNewWindow `
    -PassThru

Write-Host "Starting Flask backend on http://localhost:5001..."
try {
    python app.py --port 5001
}
finally {
    if (-not $gatewayProcess.HasExited) {
        Stop-Process -Id $gatewayProcess.Id
    }
}
