param(
    [Parameter(Mandatory = $true)]
    [string]$EnvFile,

    [string]$Python = "python"
)

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path $EnvFile)) {
    Write-Error "No existe el archivo de entorno: $EnvFile"
    exit 1
}

Write-Host "Iniciando bot con $EnvFile ..."
& $Python -m runner.main --env $EnvFile
