# 시연 환경 한 번에 띄우기 (작업 D-13) — Windows PowerShell
#
#   cd <저장소 폴더>
#   powershell -ExecutionPolicy Bypass -File scripts\windows\start_demo.ps1              # 수집부터 전부
#   powershell -ExecutionPolicy Bypass -File scripts\windows\start_demo.ps1 -SkipCollect # 이미 수집한 DB 로 바로 시연
#   powershell -ExecutionPolicy Bypass -File scripts\windows\start_demo.ps1 -Demo        # 데모 DB(실제 표본 10건)로 동작만 확인, 키 불필요
#
# 하는 일
#   1) .env 확인 (없으면 옆 폴더 ..\kr-bill-tracker\.env 를 복사해 쓸지 물어봄. 키 값은 화면에 출력하지 않음)
#   2) DB 준비 → 22대 전체 수집(weekly, 수 분) → 영향 분석 계산(impacts) → 운영 점검(health)
#   3) 조회 API(8000)와 화면 두 개(영향 보드 8501, 타임라인·워치리스트 8502)를 각각 새 창으로 실행
#   4) 가상 기업 프로필 2개가 없으면 API 로 만든 뒤 브라우저로 영향 보드를 연다
# 끄려면 새로 뜬 창 3개를 닫으면 된다.

param(
    [switch]$SkipCollect,
    [switch]$Demo,
    [string]$Python = ""
)
$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location -LiteralPath $Repo

if (-not $Python) {
    $venv = Join-Path $Repo ".venv\Scripts\python.exe"
    $Python = if (Test-Path $venv) { $venv } else { "python" }
}
Write-Host "Python: $Python"

# 0) 데모 모드: data/demo.db 를 쓰고 수집하지 않는다(이 창과 새로 뜨는 창에만 적용, .env 는 그대로)
if ($Demo) {
    $env:DATABASE_URL = "sqlite:///data/demo.db"
    $SkipCollect = $true
    New-Item -ItemType Directory -Force -Path "data" | Out-Null
    if (-not (Test-Path "data\demo.db")) { & $Python scripts\seed_demo.py --db $env:DATABASE_URL }
    Write-Host "데모 모드: data/demo.db (실제 표본 10건)" -ForegroundColor Yellow
}

# 1) .env
if (-not $Demo -and -not (Test-Path ".env")) {
    $other = Join-Path (Split-Path $Repo -Parent) "kr-bill-tracker\.env"
    if (Test-Path $other) {
        $ans = Read-Host "저장소에 .env 가 없습니다. $other 를 복사해 쓸까요? (y/n)"
        if ($ans -eq "y") { Copy-Item $other ".env"; Write-Host ".env 복사함(키 값은 표시하지 않음)" }
    }
    if (-not (Test-Path ".env")) { throw ".env 가 필요합니다. .env.example 을 복사해 ASSEMBLY_API_KEY 를 넣으세요." }
}
New-Item -ItemType Directory -Force -Path "data", "logs" | Out-Null

# 2) 수집 → 영향 분석 → 점검
& $Python -m billtrack init-db
if ($SkipCollect) {  # 리뷰(#31): 빈 DB 로 시연이 시작되지 않게
    $n = & $Python -c "from sqlalchemy import func, select; from billtrack.config import Settings; from billtrack.db import make_engine, make_session_factory; from billtrack.models import Bill; sf = make_session_factory(make_engine(Settings.from_env().database_url)); s = sf(); print(s.scalar(select(func.count()).select_from(Bill)))"
    if ([int]$n -eq 0) {
        throw "DB 에 법안이 없습니다. -SkipCollect 없이 실행해 전체 수집을 하거나, -Demo 로 데모 DB 를 쓰세요."
    }
    Write-Host "기존 DB 사용: 법안 $n건"
}
if (-not $SkipCollect) {
    Write-Host "22대 전체 수집을 시작합니다(수 분 걸립니다)..." -ForegroundColor Cyan
    & $Python -m billtrack weekly
    if ($LASTEXITCODE -ne 0) { throw "수집 실패: logs 와 위 메시지를 확인하세요." }
} else {
    & $Python -m billtrack impacts
    & $Python -m billtrack local-ai
}
& $Python -m billtrack stats
if ($Demo) {
    Write-Host "데모 DB 는 정기 실행 기록이 없어 운영 점검(health)을 건너뜁니다." -ForegroundColor Yellow
} else {
    & $Python -m billtrack health  # 종료 코드 1이어도 시연은 계속(경고만)
}

# 3) 서버와 화면
$env:API_URL = "http://127.0.0.1:8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location -LiteralPath '$Repo'; & '$Python' -m uvicorn --factory billtrack.api:create_app_from_env --port 8000"
Start-Sleep -Seconds 4
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location -LiteralPath '$Repo'; `$env:API_URL='http://127.0.0.1:8000'; & '$Python' -m streamlit run dashboard/impact_board.py --server.port 8501"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location -LiteralPath '$Repo'; `$env:API_URL='http://127.0.0.1:8000'; & '$Python' -m streamlit run dashboard/app.py --server.port 8502"

# 4) 가상 기업 프로필(시연용, 실제 기업 아님)
$companies = @(
    @{ name = "가상 AI SaaS 스타트업"; sectors = @("TECH"); keywords = @("인공지능", "개인정보", "클라우드"); exclude_keywords = @("방송"); note = "가상 기업(시연용) · 직원 30명" },
    @{ name = "가상 온라인 쇼핑몰"; sectors = @("TECH"); keywords = @("전자상거래", "광고", "입점", "소비자"); exclude_keywords = @("방송"); note = "가상 기업(시연용)" }
)
$ready = $false
for ($i = 0; $i -lt 15; $i++) {
    try { Invoke-RestMethod "$env:API_URL/health" | Out-Null; $ready = $true; break } catch { Start-Sleep -Seconds 2 }
}
if (-not $ready) {  # 리뷰(#31): API 가 안 뜨면 여기서 멈추고 이유를 알려 준다
    throw "조회 API(8000)가 30초 안에 응답하지 않았습니다. uvicorn 창의 오류를 확인하세요(이전 창이 8000번 포트를 쓰고 있으면 닫고 다시 실행)."
}
# Windows PowerShell 5.1 은 charset 없는 JSON 응답을 UTF-8 로 읽지 않아 한글 이름 비교가 틀어진다 → 바이트를 UTF-8 로 직접 디코딩
$resp = Invoke-WebRequest "$env:API_URL/companies" -UseBasicParsing
$existing = @(([System.Text.Encoding]::UTF8.GetString($resp.RawContentStream.ToArray()) | ConvertFrom-Json) | ForEach-Object { $_.name })
foreach ($c in $companies) {
    if ($existing -contains $c.name) { Write-Host "가상 기업 있음: $($c.name)"; continue }
    try {
        Invoke-RestMethod -Method Post -Uri "$env:API_URL/companies" -ContentType "application/json; charset=utf-8" `
            -Body ([System.Text.Encoding]::UTF8.GetBytes(($c | ConvertTo-Json))) | Out-Null
        Write-Host "가상 기업 추가: $($c.name)"
    } catch {
        Write-Host "가상 기업 추가 건너뜀($($c.name)): 이미 있거나 만들 수 없습니다. 화면에서 확인하세요." -ForegroundColor Yellow
    }
}
Start-Sleep -Seconds 3
Start-Process "http://localhost:8501"
Write-Host "시연 준비 완료: 영향 보드 http://localhost:8501 · 타임라인/워치리스트 http://localhost:8502 · API 문서 http://127.0.0.1:8000/docs" -ForegroundColor Green
