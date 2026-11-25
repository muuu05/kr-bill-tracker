# 정기 실행 운영 (작업 D-09)

수집은 **김병무 컴퓨터(시연 서버, D-13)** 한 곳에서만 돌린다. 열린국회정보 인증키는 각자 발급이 원칙이고(약관 제5조),
같은 DB 를 여러 사람이 동시에 갱신하면 기록이 꼬이기 때문이다.

## 1. 무엇이 언제 도나

| 작업 | 명령 | 언제 | 하는 일 |
|---|---|---|---|
| daily | `python -m billtrack daily` | 매일 03:00 | 최근 법안 목록 → 제안이유 → 알림 생성 |
| weekly | `python -m billtrack weekly` | 일요일 04:00 | 22대 전체 새로고침(빠진 변경 보정) |
| health | `python -m billtrack health` | 매일 09:00 | 실행 기록 점검(아래 3절) |

시각은 `.env` 의 `SCHEDULE_HOUR`·`WEEKLY_FULL_*` 기본값과 같다. 실행할 때마다 `sync_runs` 테이블에 기록이 남는다.

## 2. 등록 방법 (Windows)

```powershell
cd <저장소 폴더>
powershell -ExecutionPolicy Bypass -File scripts\windows\register_tasks.ps1     # 등록
Start-ScheduledTask -TaskName billtrack-daily                                    # 바로 한 번 실행
Get-Content logs\jobs\daily.log -Tail 20                                         # 결과 확인
Get-ScheduledTaskInfo billtrack-daily | Format-List LastRunTime, LastTaskResult   # 0 이 아니면 실패
powershell -ExecutionPolicy Bypass -File scripts\windows\register_tasks.ps1 -Remove   # 해제
```

- 파이썬은 기본으로 저장소의 `.venv\Scripts\python.exe` 를 쓰고, 등록 전에 `import billtrack` 을 시험한다(실패하면 등록하지 않음). 다른 파이썬은 `-Python <경로>`.
- 컴퓨터가 꺼져 있던 동안의 실행은 켜진 뒤 한 번 따라잡는다.
- 로그는 `logs\jobs\<작업>.log`(UTF-8)에 쌓이고 git 에 올리지 않는다(.gitignore).
- 작업 스케줄러는 `scripts\windows\run_job.ps1` 을 실행한다. 파이썬 종료 코드가 '마지막 실행 결과'에 그대로 나온다
  (health 는 경고·오류가 있으면 1).
- 등록 없이 같은 동작을 확인하려면:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\run_job.ps1 -Command health -Python .venv\Scripts\python.exe`

### 11/23 장애 기록

- 증상: 11/23 까지 정기 작업이 모두 `No module named billtrack` 으로 실패했는데, 작업 결과는 늘 0 이라 알아채지 못했다.
- 원인: `-Python` 없이 등록해 시스템 파이썬으로 실행됨. 예전 등록 방식은 powershell 이 파이썬 실패와 상관없이 0 으로 끝났고,
  로그 한 파일에 UTF-8 줄과 UTF-16 출력이 섞여 `Select-String` 으로도 찾기 어려웠다.
- 조치: `.venv` 파이썬으로 다시 등록, `run_job.ps1` 로 바꿔 종료 코드 전달·UTF-8 로그. 수동 `daily` 1회로 첫 성공 기록(sync_runs #3).
- 다시 등록한 뒤에도 스케줄러로 띄운 작업은 결과 코드 0 만 남기고 아무것도 쓰지 못했다. 시험용 작업으로
  powershell · cmd · python 을 각각 띄워 TEMP 폴더에 한 줄 쓰게 해 봐도 셋 다 쓰지 못했다(같은 명령을 직접 띄우면 정상).
  백신이 3개(알약 · Windows Defender · McAfee) 깔린 노트북이라 보안 프로그램 쪽을 의심하지만 확인하지 못했다.

### 작업 스케줄러가 안 되는 노트북: 시작프로그램 + 따라잡기 (`scripts/catchup.py`)

로그인할 때 시작프로그램이 `pythonw scripts/catchup.py --loop --delay 120` 을 띄운다. 창 없이 떠 있으면서
한 시간마다 `sync_runs` 를 보고, 마지막 성공이 daily 20시간 · weekly 7일보다 오래됐으면 그 작업을 돌린다.

- 노트북을 계속 켜 둘 필요는 없다. 켜고 로그인하면 밀린 작업을 따라잡는다(하루 한 번은 켜야 health 가 정상).
- 로그: `logs\jobs\catchup.log`(판단 기록), `logs\jobs\daily.log` · `weekly.log`(작업 출력).
- 시작프로그램 파일: `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\billtrack-catchup.cmd`. 지우면 꺼진다.
- 둘이 동시에 뜨지 않게 `logs\jobs\catchup.lock` 을 잡는다.
- 작업 하나가 예외로 실패해도 로그에 남기고 다음 작업과 다음 주기 확인은 계속한다.

다른 방법: 터미널을 계속 열어 둘 수 있으면 `python -m billtrack schedule`(프로세스 상주)도 된다.
Linux/macOS 는 cron 에 `0 3 * * * cd <폴더> && python -m billtrack daily >> logs/daily.log 2>&1` 처럼 등록한다.

### GitHub Actions cron 을 쓰지 않는 이유

- 실행할 때마다 빈 환경이라 SQLite DB 가 남지 않는다(매번 2만여 건 전체 수집 = 호출량 낭비).
- 인증키를 저장소 Secrets 에 넣어야 해서 키 관리 원칙(본인 키, 공유 금지)과 맞지 않는다.

## 3. 점검 (`billtrack health`)

| 상황 | 판정 |
|---|---|
| 실행 기록이 없음 | 오류 |
| 마지막 성공 daily 가 36시간보다 오래됨 | 오류 (스케줄이 멈춤) |
| 같은 오류가 최근 7일에 3번 이상 | 오류 (API 장애·키 문제 등) |
| 마지막 성공 weekly 가 8일보다 오래됨 | 경고 |
| `running` 으로 6시간 넘게 남은 실행 | 경고 (중간에 꺼짐) |
| 최근 7일 실패 실행이 있음 | 경고 |

문제가 있으면 종료 코드 1 을 낸다. 성공은 `ok`, 일부만 성공은 `partial` 로 기록되며 둘 다 성공으로 본다.
`billtrack stats` 로 최근 실행 3건과 DB 현황을 함께 볼 수 있다.

## 4. 문제가 생기면

1. `logs\jobs\daily.log` 마지막 부분과 `billtrack health` 결과를 본다.
2. 인증키 오류 → `.env` 확인. API 장애(5xx) → 다음 실행에서 자동 재시도되므로 반복될 때만 대응.
3. 시연(12/2) 전날에는 수동으로 `daily` 를 한 번 돌리고 `health` 가 "문제 없음"인지 확인한다(R-05 체크리스트).
