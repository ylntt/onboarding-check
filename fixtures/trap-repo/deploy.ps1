# 部署脚本（Windows PowerShell 专用）
$ErrorActionPreference = "Stop"
$workdir = "C:\deploy\trap"
Set-Location $workdir
Copy-Item -Path ".\dist\*" -Destination "$workdir\release" -Recurse
Write-Host "deployed"