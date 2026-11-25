# 정기 실행 등록 (작업 D-09) — Windows 작업 스케줄러
#
#   cd <저장소 폴더>
#   powershell -ExecutionPolicy Bypass -File scripts\windows\register_tasks.ps1            # 등록
#   powershell -ExecutionPolicy Bypass -File scripts\windows\register_tasks.ps1 -Remove    # 해제
#
# 등록되는 작업 (시각은 config.py 기본값과 같게 맞춤)
#   billtrack-daily   매일 03:00   python -m billtrack daily   → logs\jobs\daily.log
#   billtrack-weekly  일요일 04:00 python -m billtrack weekly  → logs\jobs\weekly.log
#   billtrack-health  매일 09:00   python -m billtrack health  → logs\jobs\health.log
# 각 작업은 run_job.ps1 을 실행한다(UTF-8 로그, 파이썬 종료 코드를 작업 결과로 전달).
# -Python 을 주지 않으면 저장소의 .venv\Scripts\python.exe 를 쓴다(없으면 등록하지 않고 멈춤).
# 등록 전에 그 파이썬으로 'import billtrack' 을 시험한다. 시스템 파이썬으로 등록돼 매번
# 'No module named billtrack' 으로 실패하던 11/23 장애가 다시 나지 않게 하기 위해서다(#44 리뷰).
# 인증키는 저장소 폴더의 .env 에서 읽는다(이 스크립트에 키를 넣지 않는다).
# 컴퓨터가 꺼져 있던 시간의 실행은 켜진 뒤 한 번 따라잡는다(StartWhenAvailable).

param(
    [string]$Python = "",
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Names = "billtrack-daily", "billtrack-weekly", "billtrack-health"
$Runner = Join-Path $Repo "scripts\windows\run_job.ps1"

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

if (-not $Python) { $Python = Join-Path $Repo ".venv\Scripts\python.exe" }
if (-not (Test-Path -LiteralPath $Python)) {
    throw "파이썬을 찾을 수 없습니다: $Python`n저장소에 .venv 를 만들고 'pip install -e .' 한 뒤 다시 실행하거나, -Python 으로 경로를 지정하세요."
}
$Python = (Resolve-Path -LiteralPath $Python).Path
$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"  # PS 5.1 은 Stop 상태에서 네이티브 stderr 를 오류로 바꿔 멈춘다
& $Python -c "import billtrack" *> $null
$importOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prev
if (-not $importOk) {
    throw "이 파이썬에는 billtrack 이 설치돼 있지 않습니다: $Python`n저장소 폴더에서 '$Python -m pip install -e .' 를 실행한 뒤 다시 등록하세요."
}
Write-Host "사용할 파이썬: $Python (import billtrack 확인)"

function New-Job([string]$Command) {
    $arg = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Runner`" " +
        "-Command $Command -Python `"$Python`""
    New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg -WorkingDirectory $Repo
}

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask -TaskName "billtrack-daily" -Force -Settings $settings `
    -Action (New-Job "daily") -Trigger (New-ScheduledTaskTrigger -Daily -At 3:00am) | Out-Null
Register-ScheduledTask -TaskName "billtrack-weekly" -Force -Settings $settings `
    -Action (New-Job "weekly") `
    -Trigger (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 4:00am) | Out-Null
Register-ScheduledTask -TaskName "billtrack-health" -Force -Settings $settings `
    -Action (New-Job "health") -Trigger (New-ScheduledTaskTrigger -Daily -At 9:00am) | Out-Null

Get-ScheduledTask -TaskName $Names | Format-Table TaskName, State
Write-Host "등록 완료 (python: $Python)" -ForegroundColor Green
Write-Host "바로 한 번: Start-ScheduledTask -TaskName billtrack-health; 결과: Get-Content logs\jobs\health.log -Tail 20"
