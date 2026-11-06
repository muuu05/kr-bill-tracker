# 조회 API (D-07)

대시보드(V-03·V-04)와 이후 화면이 DB 대신 호출하는 HTTP API. FastAPI 로 만들었고, 실행하면 `/docs` 에 대화형 문서가 자동으로 생긴다.

## 실행

```bash
pip install -e ".[api,ui]"
python scripts/seed_demo.py                     # (선택) 키 없이 실제 응답 표본 10건으로 data/demo.db 생성
# .env 의 DATABASE_URL 을 쓴다. 데모 DB 를 보려면 DATABASE_URL=sqlite:///data/demo.db
uvicorn --factory billtrack.api:create_app_from_env --port 8000
streamlit run dashboard/app.py                  # 다른 터미널, API_URL 기본값 http://127.0.0.1:8000
```

Windows PowerShell 에서 환경변수를 잠깐 바꿀 때: `$env:DATABASE_URL="sqlite:///data/demo.db"`.

## 엔드포인트

| 메서드·경로 | 용도 | 주요 인자 |
|---|---|---|
| `GET /health` | 상태와 DB 법안 수 | – |
| `GET /bills` | 법안 목록(제안일 최신순) | `q`(법안명 부분 일치), `committee`, `era`, `limit`≤200, `offset` |
| `GET /bills/{bill_id}` | 법안 상세 + 단계별 일정(`steps`) + 수집 이후 변화(`history`) + 원본 행(`raw`) | – |
| `GET /watchlists` | 워치리스트와 알림 수 | – |
| `POST /watchlists` | 워치리스트 추가(키워드·소관위 중 하나 필수, 이름 중복 422) | `name`, `keywords`, `exclude_keywords`, `committees` |
| `DELETE /watchlists/{id}` | 삭제(딸린 알림도 삭제) | – |
| `POST /watchlists/preview` | 저장 없이 조건에 걸리는 법안과 사유 | 위 조건 + `limit` |
| `GET /alerts` | 알림 목록(최신순) | `watchlist_id`, `undelivered`, `limit` |

목록·상세·미리보기 응답에는 `source` 필드로 출처(열린국회정보 Open API)를 싣는다.

## 설계 메모

- **미리보기와 실제 알림이 같은 규칙**: `POST /watchlists/preview` 는 DB 에서 부분 일치로 후보를 좁힌 뒤
  `alerts.evaluate`(실제 알림 생성과 같은 함수)로 최종 판정한다. 화면에서 본 결과와 알림이 어긋나지 않게 하기 위해서다.
- **단계별 일정(`steps`)**: 원본 행의 날짜 필드를 순서대로 보여 준다. 필드 이름은 `tests/fixtures/real` 의 실제 응답에서 확인했지만,
  라벨(회부·상정·처리·의결·이송)은 이름과 표본 값으로 **해석한 것**이라 공식 명세서와 대조가 필요하다.

  | 필드 | 라벨 | 결과 필드 |
  |---|---|---|
  | `PPSL_DT` | 발의·제출 | |
  | `JRCMIT_CMMT_DT` / `JRCMIT_PRSNT_DT` / `JRCMIT_PROC_DT` | 소관위 회부 / 상정 / 처리 | `JRCMIT_PROC_RSLT` |
  | `LAW_CMMT_DT` / `LAW_PRSNT_DT` / `LAW_PROC_DT` | 법사위 회부 / 상정 / 처리 | `LAW_PROC_RSLT` |
  | `RGS_PRSNT_DT` / `RGS_RSLN_DT` | 본회의 상정 / 의결 | `RGS_CONF_RSLT` |
  | `GVRN_TRSF_DT` / `PROM_DT` | 정부 이송 / 공포 | |

- **변화 이력(`history`)**: 수집기가 만든 이벤트(NEW_BILL·BILL_CHANGED·SUMMARY_READY). 알림 제외 대상(GOV_ 접두어)은 이벤트가 없어 버전 기록으로 대신한다.
- 인증이 없다. **로컬·시연용**이므로 외부에 열지 않는다(기본 `127.0.0.1`).
- 테스트: `tests/test_api.py` (실제 응답 표본 10건을 수집기 경로로 넣고 API 로 검증).
