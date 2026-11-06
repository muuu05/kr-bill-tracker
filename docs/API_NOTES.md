# 열린국회정보 Open API 메모

출처: <https://open.assembly.go.kr/portal/openapi/main.do> (이용약관 제5조 인증키 양도 금지, 제7조 출처표시).
아래는 개발 중(2026-10-14) 실제 호출·명세로 **확인한 것**과 **확인하지 못한 것**을 구분한 기록입니다.

## 확인한 것

- 호출 형식: `https://open.assembly.go.kr/portal/openapi/<서비스명>?KEY=&Type=json&pIndex=&pSize=&…`
- 기본 인자: `KEY`(기본은 sample 키), `Type`(기본 xml), `pIndex`(기본 1), `pSize`(기본 100, 한 번에 최대 1,000 — ERROR-336)
- **키 없이 호출(sample 모드)**: `pIndex`/`pSize` 를 무시하고 항상 같은 첫 5건을 돌려줌. `list_total_count` 는 실제 전체 건수. → 키 없이는 수집 불가
- JSON 응답: `{"<서비스>":[{"head":[{"list_total_count":N},{"RESULT":{"CODE","MESSAGE"}}]},{"row":[...]}]}`.
  오류/데이터 없음은 최상위 `{"RESULT":{"CODE":...}}`
- 메시지 코드: ERROR-300 필수값 누락 · 290 인증키 무효 · 337 일별 트래픽 제한 초과 · 310 서비스 없음 ·
  333 요청위치 정수 아님 · 336 최대 1,000건 · 500 서버 오류 · 600 DB 연결 오류 · 601 SQL 오류 · 990 인증서 폐기 ·
  INFO-000 정상 · INFO-200 데이터 없음 · INFO-300 관리자에 의한 키 제한
- 요청제한횟수: 명세에 200000 (단위 불명, ERROR-337 문구는 "일별 트래픽")

| 용도 | 서비스명 | 확인한 사항 |
|---|---|---|
| 의안 목록·상태(통합) | `ALLBILLV2` | `ERACO`(예: 제22대) 필수, 선택 필터는 부분 일치, 기본 정렬 BILL_NO 내림차순, 22대 21,912행, 과방위(`JRCMIT_NM`) 917건 |
| 제안이유·주요내용 | `BPMBILLSUMMARY` | `BILL_NO` 필수, 출력 BILL_NO·BILL_NAME·BILL_ID·SUMMARY·AGE. 같은 BILL_NO 로 PRC_/GOV_ 두 행이 오고 GOV_ 쪽 SUMMARY 는 null → `BILL_ID` 로 골라야 함 |
| 의안 원문 링크 | `BILLRCPV2` | `BILL_ID` 필수(건별 조회), HWP/PDF URL·비용추계서. 제안이유 텍스트는 없음 |
| 본회의 표결(의원별) | `nojepdqqaweusdfbi` | `BILL_ID`+`AGE` 필수, HG_NM·POLY_NM·MONA_CD·RESULT_VOTE_MOD·VOTE_DATE |
| 의안별 표결 현황 | `ncocpgfiaoituanbr` | YES/NO/BLANK_TCNT 등 |
| 의원 정보 | `ALLNAMEMBER` | `MONA_CD == NAAS_CD` 확인 |
| 입법예고(진행 중) | `nknalejkafmvgzmpt` | 진행 중 246건(2026-10-14), 종료일 `NOTI_ED_DT` |

## 데이터 함정 (직접 관찰)

- `BILL_NO` 는 유일하지 않다(PRC_/GOV_ 접두어 쌍). → 기본키는 `BILL_ID`
- 공백 한 칸(`" "`)이 들어간 필드가 있다 → `normalize.clean_value`
- 접수 직후 법안은 `JRCMIT_NM` 이 비어 있다 → 위원회 필터만으로 수집하면 놓침
- 제안이유 텍스트에 머리말 줄이 있고 특수문자가 깨진 경우('ㆍ' → '？')가 있다 → 내용은 고치지 않고 통계로만 관리(D-03)
- 의원 정보는 이름이 아니라 코드(`MONA_CD`)로 조인(지역구 표기가 API마다 다름)
- `ALLBILLV2` 에는 시행일 필드가 없다(공포일 `PROM_DT` 만) / 분야 라벨 API는 없다(소관위원회가 대용)

## 확인하지 못한 것 (중요)

- `ALLBILLV2` 의 **33개 출력 필드 전체 목록**: 이 저장소 작성 시점에 브라우저 접근이 실패해 다시 확인하지 못했습니다.
  코드는 `normalize.FIELD_CANDIDATES` 의 **후보 이름**으로 핵심 컬럼을 채우고, 검증된 이름은 `VERIFIED_FIELDS` 에만 둡니다.
  → 작업 **D-01**: 인증키로 `billtrack inspect ALLBILLV2 --save tests/fixtures/real` 실행 후 결과로 확정.
- 키가 있을 때의 실제 페이지 이동 동작, 입법예고 API의 전체 필드, 표결 `반대/기권` 값의 실제 표기.

## 실제 인증키로 확인한 내용 (2026-10-29)

- `ALLBILLV2`, 필터 `ERACO=제22대`: 전체 22,255건, 확인 응답 5행.
- 원본 응답 저장: `tests/fixtures/real/ALLBILLV2_a949353f.json` (인증키 미포함)
- 값 확인: `BILL_ID`, `BILL_NO`, `BILL_NM`, `PPSR_KND`, `PPSR_NM`, `PPSL_DT`
- 소관위원회 필드는 `JRCMIT_NM`, 처리 결과는 `RGS_CONF_RSLT`에서 확인했다. 처리 결과 후보에는 `LAW_PROC_RSLT`, `JRCMIT_PROC_RSLT`도 포함한다.
- 공포일 필드명은 `PROM_DT`로 확인했다. 이번 표본에서는 값이 `null`이었다. 최신 제22대 의안도 접수 단계라 위원회·공포일·처리 결과 값이 비어 있을 수 있다.

### 제21대 실제 응답 표본

- `ALLBILLV2`, 필터 `ERACO=제21대`: 전체 26,721건, 확인 응답 5행.
- 원본 샘플: `tests/fixtures/real/ALLBILLV2_e2d4437d.json` (인증키 미포함)
- `JRCMIT_NM`에서 `문화체육관광위원회`, `RGS_CONF_RSLT`에서 `임기만료폐기`를 실제 확인했다.
- `PROM_DT` 필드는 응답에 있었지만 이 표본에서는 `null`이었다. 따라서 `promulgated_on` 매핑은 `PROM_DT`로 유지한다.