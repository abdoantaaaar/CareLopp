$ErrorActionPreference = 'Stop'

Write-Warning 'This command now starts the backend only. Start Expo in a second terminal with: npx expo start --clear'
& (Join-Path $PSScriptRoot 'start-careloop-backend.ps1')
