# kr-bill-tracker — 국회 법안 추적·AI 요약 플랫폼 (B2B 프로토타입)

열린국회정보 Open API 의 법안 데이터를 매일 수집해 **변화를 감지**하고, 대관·법무·협회·기자·연구자 같은
**전문 사용자의 워치리스트(키워드·제외어·소관위)** 에 맞는 법안만 알려 주는 프로젝트입니다(조별 과제).
왜 B2B 인가: 법안은 통과까지 오래 걸리고 개인에게 영향이 닿는 시점이 멀지만, 의견을 내거나 내부 대응을 준비해야 하는 전문 사용자에게는
**미리 아는 시간(리드타임)** 자체가 가치이기 때문입니다(이 판단은 검증되지 않은 가설임).

> 상태: **프로토타입.** 수집·변화감지·워치리스트 알림·스케줄러 구현·테스트 완료.
> 실제 인증키로 필드 매핑(D-01)과 제22대 전체 수집(D-02, 고유 의안 22,482건, 2026-11-04)을 검증했습니다(`docs/API_NOTES.md`, `docs/D-02.md`).
> 처음 받은 사람은 아래 "처음 실행"으로 본인 키와 환경부터 확인하세요.

## 구성
| 위치 | 내용 |
|---|---|
| `src/billtrack/client.py` | API 클라이언트(호출 간격·재시도·키 마스킹·오류코드·페이지 이상 감지) |
| `src/billtrack/crawler.py` | 수집 모드 recent/committee/full, 제안이유 수집, 하루/주간 실행 |
| `src/billtrack/normalize.py` | 공백 정리, 해시, 필드 diff, 핵심 컬럼 매핑(후보/검증 구분) |
| `src/billtrack/alerts.py` | 워치리스트 매칭, 알림 생성, Markdown 다이제스트 |
| `src/billtrack/scheduler.py`, `cli.py` | 정기 실행, 명령줄 |
| `docs/` | 아키텍처(그림 포함), API 메모, AI 명세, **작업 메뉴(TASK_MENU)** |
| `CONTRIBUTING.md` | 브랜치 전략(Git Flow 축약), 작업 선택 방법, 비밀키 규칙 |

## 처음 실행
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env            # ASSEMBLY_API_KEY 에 본인 키 (https://open.assembly.go.kr 에서 발급)
pytest                           # 합성 데이터 테스트
python scripts/smoke_test.py     # ① 실제 키로 페이지 이동·필드·멱등성 확인(약 8회 호출)
billtrack inspect ALLBILLV2 --save tests/fixtures/real   # ② 실제 필드명 확인·샘플 저장
```
②의 출력에서 `normalize.FIELD_CANDIDATES` 의 "(없음)" 항목을 실제 필드명으로 고치세요(작업 D-01).

## 사용
```bash
billtrack watch add AI규제 -k 인공지능 -k AI -x 지원 -c 과학기술   # 워치리스트
billtrack sync --mode recent        # 최신 접수분  (committee | full 도 가능)
billtrack summaries                 # 제안이유 수집
billtrack digest --mark-delivered   # 매칭된 법안·변경 필드 요약(Markdown)
billtrack daily                     # 위 과정을 하루치로 한 번에
billtrack schedule                  # 매일 03:00 · 매주 일 04:00(KST) 상주 실행
billtrack stats
```
인증키 없이 `inspect` 만 sample 모드(5건)로 가능합니다. 나머지는 키가 없으면 안내 후 종료합니다.

## 조회 API · 대시보드
```bash
pip install -e ".[api,ui]"
python scripts/seed_demo.py                                  # (선택) 키 없이 실제 응답 표본 10건으로 data/demo.db
uvicorn --factory billtrack.api:create_app_from_env --port 8000   # DATABASE_URL 의 DB 를 읽음, 문서: /docs
streamlit run dashboard/app.py                               # 법안 타임라인 · 워치리스트 화면
```
엔드포인트와 설계는 `docs/API.md`, 화면 흐름은 `docs/WIREFRAME.md`.

## 알아 둘 점
- 같은 `BILL_NO` 에 `BILL_ID` 접두어(PRC_/GOV_)만 다른 레코드가 있어 기본키는 `BILL_ID`. GOV_ 는 저장하되 알림·요약에서 기본 제외(`EXCLUDE_ID_PREFIXES`).
- 위원회 필터만 쓰면 접수 직후 법안을 놓쳐서 `recent` 모드를 함께 씁니다.
- 한국어 매칭은 부분 문자열(형태소 분석 없음)이라 오탐·미탐이 있습니다.
- 출처 표시: 열린국회정보 Open API (이용약관 제7조). AI 요약은 원문 확인이 필요하다는 고지와 함께 쓰세요.

## 팀 작업
`docs/TASK_MENU.md` 에서 작업을 골라 가세요(3명, 공통 3개를 뺀 필수 55점 → 1인당 약 18점). 진행 상태는 Notion 보드에서 관리합니다.
GitHub 업로드: `bash scripts/bootstrap_github.sh` (스크립트 상단 설명 참고).
