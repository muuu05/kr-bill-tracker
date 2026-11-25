# 시연 환경 (작업 D-13)

시연은 김병무 노트북 한 대에서 돌린다(수집·인증키도 이 컴퓨터 한 곳, docs/OPERATIONS.md).

## 0. 동작만 먼저 확인 (키·네트워크 불필요)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start_demo.ps1 -Demo
```

`data/demo.db`(실제 표본 10건)로 API·화면 두 개를 띄운다. 업종 표본이 적어 '우리 업종'은 비어 있을 수 있다.
확인이 끝나면 새로 뜬 창 3개를 닫고 1번(전체 수집)으로 넘어간다.

## 1. 처음 한 번 (또는 시연 전날)

```powershell
cd <저장소 폴더>
powershell -ExecutionPolicy Bypass -File scripts\windows\start_demo.ps1
```

1. `.env` 확인 (없으면 옆 `kr-bill-tracker` 폴더의 `.env` 를 복사할지 묻는다)
2. 22대 전체 수집 `billtrack weekly` (약 430번 호출, 수 분). weekly 가 끝나면 입법예고 수집 → 영향 분석(`impacts`) → 3줄 요약(`local-ai`)이 자동으로 이어진다 → `billtrack stats`·`health`
3. 조회 API(8000), 영향 보드(8501), 타임라인·워치리스트(8502)를 각각 새 창으로 실행
4. 가상 기업 프로필 2개(시연용, 실제 기업 아님)를 만들고 영향 보드를 연다

## 2. 시연 당일

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\start_demo.ps1 -SkipCollect
```

수집 없이 이미 있는 DB 로 바로 띄운다. 인터넷이 없어도 동작한다.
**전제**: 이 컴퓨터에서 1번(전체 수집)을 한 번 이상 끝냈고 `.venv` 에 의존성이 설치돼 있어야 한다.
DB 에 법안이 없으면 스크립트가 시작하지 않고 안내를 출력한다. 영향 분석 결과는 `billtrack impacts` 로 바뀐 법안만 다시 계산한다.
조회 API 가 30초 안에 뜨지 않으면 스크립트가 멈추고 uvicorn 창을 확인하라고 알려 준다.

## 3. 영향 분석 결과 저장 (D-11)

- `billtrack impacts`: 바뀐 법안만 다시 계산해 `bill_impacts`·`bill_impact_sectors` 테이블에 저장
  (법안 원본·제안이유·업종 사전·분석기 버전 중 하나라도 바뀌면 다시 계산)
- `billtrack daily`·`weekly` 가 끝나면 입법예고(D-05)를 수집한 뒤 자동으로 실행된다
- 기업 영향 응답에 입법예고 마감일·의견 제출 링크(`notice`)와 최근 7일 변동(`changed_this_week`)이 붙는다.
  영향 보드 상단 숫자: 관련 법안 · 확정에 가까운 법안 · 의견 제출 가능 · 이번 주 변동
- 영향 보드 탭(11/23~): 우리 업종 · 진행 중(공포 전) / 모든 기업 공통 / 이미 확정된 법(공포) / 업종별 현황.
  같은 법률을 고치는 법안은 API `per_law=true` 로 하나로 묶어 보여 준다(시연 순서는 docs/DEMO_SCENARIO.md 3절)
- 사전(dictionaries/law_sector.csv)이나 분석 규칙을 고쳤으면 `billtrack impacts --force`
- API 는 저장 결과가 모든 법안에 있고 최신일 때만(입력 키로 확인) SQL 집계를 쓰고,
  하나라도 없거나 오래됐으면 요청 때 계산한다(결과는 같다. 테스트로 확인)
- `billtrack impacts`·`local-ai` 를 직접 실행했을 때 실패하면 종료 코드 1(daily·weekly 안에서는 수집 결과를 지키려고 계속 진행)

참고 측정(합성 데이터 2.2만 건, 개발 노트북 아님): 처음 계산 약 17초, 바뀐 것 없을 때 0.7초,
`/sectors`·`/bills?sector=` 0.1초 이내, 기업별 영향 조회 약 1.7초.

## 4. 장애 대비

| 상황 | 대응 |
|---|---|
| 수집 실패(키·네트워크) | `-SkipCollect` 로 이전 DB 사용. DB 가 없으면 `python scripts/seed_demo.py` 데모 DB(실제 표본 10건) |
| 포트가 이미 사용 중 | 이전에 띄운 창을 닫고 다시 실행 |
| 화면이 느림 | 시연 전에 영향 보드 '업종별 현황' 탭을 한 번 열어 둔다 |
| 전부 안 됨 | 미리 찍어 둔 화면 캡처로 진행(R-05) |
