# A-06 법안 유사도 군집화 분석 보고서

## 1. 분석 목적

TF-IDF와 코사인 유사도를 활용해 입법 목적이 유사한 법안들을 군집화하고, 처리결과 데이터와 비교해 대안반영 관계를 점검한다.

텍스트 유사성이 높다는 사실만으로 공식적인 법안 병합 또는 대안반영 관계가 성립한다고 판단하지 않는다.

## 2. 분석 데이터 및 방법

- 데이터 출처: 프로젝트 데이터베이스의 법안 정보
- 전체 수집 법안: 22,482건
- 제안이유가 수집된 법안: 265건
- 실제 군집화 대상: 265건
- 벡터화: 문자 단위 2~4그램 TF-IDF
- 유사도: 코사인 유사도
- 군집화: 완전 연결 방식(Complete Linkage)
- 유사도 임계값: 0.8(잠정)

## 3. 군집화 분석 결과

| 항목 | 결과 |
|---|---:|
| 전체 군집 | 229개 |
| 2건 이상인 군집 | 5개 |
| 다중 법안 군집에 포함된 법안 | 41건 |
| 최대 군집 크기 | 29건 |

### 주요 발견

최대 군집에는 「아동학대범죄의 처벌 등에 관한 특례법」, 「민영교도소 등의 설치·운영에 관한 법률」, 「대통령 등의 경호에 관한 법률」 등 서로 다른 법률의 개정안이 포함되었다.

확인한 제안이유 원문에 따르면, 이 법안들은 어려운 한자어·외래어 등의 법률용어를 쉬운 우리말로 정비해 국민의 법률 접근성과 가독성을 높이려는 공통 목적을 가진다. 따라서 서로 다른 법률을 개정하더라도 공통 입법 목적에 따라 유사 법안군으로 묶일 수 있음을 확인했다.

다만 해당 군집이 공식적인 병합·대안반영 관계라는 의미는 아니다.

### 공통 문구 영향 점검

최대 군집 29건을 대상으로 제목과 제안이유를 분리해 비교했다.

| 비교 항목 | 법안 제목 | 제안이유 |
|---|---:|---:|
| 평균 유사도 | 0.112 | 0.849 |
| 유사도 0.8 이상인 쌍 | 0/406쌍 | 307/406쌍 |

제안이유의 공통 문구가 군집화에 큰 영향을 미쳤다. 그러나 이 문구는 공통 입법 목적을 설명하므로 무조건 제거하지 않았다.

## 4. 대안반영 관계 점검

### 전체 데이터베이스

- 대안반영폐기 법안: 4,604건
- 그중 제안이유가 있는 법안: 29건
- 그중 제안이유가 없는 법안: 4,575건

### 다중 법안 군집 41건의 처리결과

| 처리결과 | 건수 |
|---|---:|
| 미확인(NULL) | 35건 |
| 원안가결 | 4건 |
| 수정가결 | 2건 |
| 대안반영폐기 | 0건 |

현재 저장된 처리결과만으로는 어떤 특정 법안이 어느 대안에 공식적으로 반영되었는지 확정할 수 없다. 텍스트 기반 유사 법안군과 공식 대안반영 관계는 별도로 취급한다.

## 5. Human review evaluation

- Review file: `outputs/a06/human_review_final20.csv`
- Reviewed pairs: 20
- Positive pairs: 20
- Negative pairs: 0
- Sample precision: 100.00%
- Official merger verification: not evaluated

The 20 reviewed pairs share the same legislative purpose according to
their collected proposal summaries.

Review groups:
- C001 and C002: plain-language legal terminology reform
- C003: science institute technology transfer and startup rules
- C004: public employee harassment protection
- C005: criminal justice system reform

The first 14 pairs were selected across five clusters.
The additional six pairs were selected from C001.

This is a non-random within-cluster sample. The observed 100% precision
must not be interpreted as overall clustering accuracy or recall.
Textual similarity does not prove official bill merger relationships.

## 6. 한계 및 후속 과제

1. 전체 22,482건 중 제안이유가 있는 265건만 텍스트 군집화에 사용했다.
2. 반복되는 공통 입법 목적 문구가 유사도에 크게 작용한다.
3. 텍스트 유사성은 공식 병합·대안반영 관계를 증명하지 않는다.
4. 사람 검토가 아직 완료되지 않아 정밀도는 산출할 수 없다.
5. 임계값 0.8은 잠정 설정이며 사람 검토 결과에 따라 재검토해야 한다.
6. 공식 대안반영 관계를 검증하려면 법안 간 연결을 확인할 수 있는 추가 근거 데이터가 필요하다.

## 7. 결과물

- `outputs/a06/bill_clusters.csv`: 법안 군집 결과
- `outputs/a06/human_review_sample.csv`: 최초 검토 표본(한 군집에 편중)
- `outputs/a06/human_review_balanced.csv`: 군집별 분산 검토 표본
- `scripts/evaluate_a06.py`: 검토 결과 집계 코드

## 8. 결론

제안이유가 확보된 국회 법안 265건에 대해 TF-IDF와 완전 연결 군집화를 적용하여 229개 군집을 도출했다. 이 중 5개 군집에 41개 법안이 포함되었으며, 서로 다른 법률 개정안들이 공통 입법 목적을 공유하는 사례를 확인했다.

향후 제안이유 수집 범위를 확대하고, 공식 대안반영 관계를 추가 검증하며, 사람이 직접 검토한 표본으로 군집 결과의 신뢰성을 평가해야 한다.
