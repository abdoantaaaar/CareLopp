$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $projectRoot 'backend'
$conda = Get-Command 'conda' -ErrorAction Stop

Write-Host 'Starting FastAPI and the RAG worker in Conda environment: careloop-ai'
Write-Host 'Press Ctrl+C once to stop the complete backend.'
Push-Location $backendRoot
try {
    & $conda.Source run --no-capture-output -n careloop-ai python -m app.cli.dev_server
} finally {
    Pop-Location
}
