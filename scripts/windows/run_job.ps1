# 정기 실행 한 건 (작업 D-09). register_tasks.ps1 이 작업 스케줄러에 이 파일을 등록한다.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\run_job.ps1 -Command health -Python .venv\Scripts\python.exe
#
# - 로그: logs\jobs\<명령>.log (UTF-8 한 가지로만 쓴다)
# - 파이썬을 부르기 전에 시작 줄을 먼저 쓴다 → 파이썬이 뜨지 않아도 실행 흔적과 실행 사용자가 남는다
# - 파이썬 종료 코드를 그대로 돌려준다 → 작업 스케줄러의 '마지막 실행 결과'에 실패가 보인다
#   (예전 방식은 powershell 이 늘 0 으로 끝나 실패가 숨었다)

param(
    [Parameter(Mandatory = $true)][ValidateSet("daily", "weekly", "health")][string]$Command,
    [string]$Python = ""
)
$ErrorActionPreference = "Continue"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location -LiteralPath $Repo
if (-not $Python) { $Python = Join-Path $Repo ".venv\Scripts\python.exe" }  # 기본은 저장소 .venv(#44 리뷰)
$LogDir = Join-Path $Repo "logs\jobs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir "$Command.log"
$env:PYTHONIOENCODING = "utf-8"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

function Write-Log([string[]]$Lines) { Add-Content -LiteralPath $Log -Encoding UTF8 -Value $Lines }

Write-Log "==== $(Get-Date -Format s) start $Command (user=$env:USERNAME, python=$Python)"
try {
    $out = & $Python -m billtrack $Command 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
} catch {
    $out = @("$_")
    $code = 9009
}
if ($null -eq $code) { $code = 1 }
if ($out) { Write-Log $out }
Write-Log "==== $(Get-Date -Format s) end $Command exit=$code"
exit $code
