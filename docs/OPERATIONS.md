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
Get-Content logs\daily.log -Tail 20                                              # 결과 확인
powershell -ExecutionPolicy Bypass -File scripts\windows\register_tasks.ps1 -Remove   # 해제
```

- 가상환경을 쓰면 `-Python .venv\Scripts\python.exe` 를 붙인다.
- 컴퓨터가 꺼져 있던 동안의 실행은 켜진 뒤 한 번 따라잡는다.
- 로그는 `logs\` 에 쌓이고 git 에 올리지 않는다(.gitignore).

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

1. `logs\daily.log` 마지막 부분과 `billtrack health` 결과를 본다.
2. 인증키 오류 → `.env` 확인. API 장애(5xx) → 다음 실행에서 자동 재시도되므로 반복될 때만 대응.
3. 시연(12/2) 전날에는 수동으로 `daily` 를 한 번 돌리고 `health` 가 "문제 없음"인지 확인한다(R-05 체크리스트).
