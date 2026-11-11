# 정기 실행 등록 (작업 D-09) — Windows 작업 스케줄러
#
#   cd <저장소 폴더>
#   powershell -ExecutionPolicy Bypass -File scripts\windows\register_tasks.ps1            # 등록
#   powershell -ExecutionPolicy Bypass -File scripts\windows\register_tasks.ps1 -Remove    # 해제
#
# 등록되는 작업 (시각은 config.py 기본값과 같게 맞춤)
#   billtrack-daily   매일 03:00   python -m billtrack daily   → logs\daily.log
#   billtrack-weekly  일요일 04:00 python -m billtrack weekly  → logs\weekly.log
#   billtrack-health  매일 09:00   python -m billtrack health  → logs\health.log
# 인증키는 저장소 폴더의 .env 에서 읽는다(이 스크립트에 키를 넣지 않는다).
# 컴퓨터가 꺼져 있던 시간의 실행은 켜진 뒤 한 번 따라잡는다(StartWhenAvailable).

param(
    [string]$Python = "python",
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Names = "billtrack-daily", "billtrack-weekly", "billtrack-health"

if ($Remove) {
    foreach ($n in $Names) {
        if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $n -Confirm:$false
            Write-Host "해제: $n"
        }
    }
    return
}

if (-not (Test-Path (Join-Path $Repo ".env"))) {
    Write-Warning ".env 가 없습니다. ASSEMBLY_API_KEY 를 넣은 .env 를 먼저 만드세요."
}
New-Item -ItemType Directory -Force -Path (Join-Path $Repo "logs") | Out-Null

function New-Job([string]$Command, [string]$Log) {
    $cmd = "Set-Location -LiteralPath '$Repo'; " +
        "Add-Content -Path 'logs\$Log' -Value ('==== ' + (Get-Date -Format s)); " +
        "& '$Python' -m billtrack $Command *>> 'logs\$Log'"
    New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -Command `"$cmd`""
}

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask -TaskName "billtrack-daily" -Force -Settings $settings `
    -Action (New-Job "daily" "daily.log") -Trigger (New-ScheduledTaskTrigger -Daily -At 3:00am) | Out-Null
Register-ScheduledTask -TaskName "billtrack-weekly" -Force -Settings $settings `
    -Action (New-Job "weekly" "weekly.log") `
    -Trigger (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 4:00am) | Out-Null
Register-ScheduledTask -TaskName "billtrack-health" -Force -Settings $settings `
    -Action (New-Job "health" "health.log") -Trigger (New-ScheduledTaskTrigger -Daily -At 9:00am) | Out-Null

Get-ScheduledTask -TaskName $Names | Format-Table TaskName, State
Write-Host "등록 완료. 바로 한 번 돌려 보려면: Start-ScheduledTask -TaskName billtrack-daily" -ForegroundColor Green
