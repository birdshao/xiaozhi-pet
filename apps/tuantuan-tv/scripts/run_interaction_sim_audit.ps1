$ErrorActionPreference = "Stop"
$env:JAVA_HOME = "C:\Users\bird\AppData\Local\Android\jdk17"
$env:ANDROID_HOME = "C:\Users\bird\AppData\Local\Android\Sdk"
$env:Path = "$env:JAVA_HOME\bin;$env:Path"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

Write-Host "[SIM-AUDIT] 运行团团 TV 交互模拟自查与全量单测..." -ForegroundColor Cyan
& "C:\Users\bird\AppData\Local\Android\gradle-8.7\bin\gradle.bat" testDebugUnitTest --offline

$reportPath = Join-Path $projectRoot "app\build\reports\interaction_sim_audit.md"
if (Test-Path $reportPath) {
    Write-Host "`n================ 体感与逻辑模拟自查报告 ================" -ForegroundColor Green
    Get-Content $reportPath -Encoding UTF8
} else {
    Write-Warning "未找到自查报告: $reportPath"
    exit 1
}

$uiReportPath = Join-Path $projectRoot "app\build\reports\robolectric_ui_audit.md"
if (Test-Path $uiReportPath) {
    Write-Host "`n================ Robolectric 真实 UI 自动化报告 ================" -ForegroundColor Green
    Get-Content $uiReportPath -Encoding UTF8
} else {
    Write-Warning "未找到 Robolectric UI 报告: $uiReportPath"
    exit 1
}
