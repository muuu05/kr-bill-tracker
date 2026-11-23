# 법률명 → 업종 사전 (작업 A-10)

| 파일 | 내용 |
|---|---|
| `law_sector_draft.csv` | `python scripts/build_sector_dict.py` 가 만든 **초안**(git 에 올리지 않아도 됨) |
| `law_sector.csv` | 사람이 검토해 **확정한 사전**. 영향 분석기(`billtrack.impact`)와 API 가 읽는다. v0(11/23): 시작값 28개 법률 |
| `committee_sector.csv` | 소관위원회 → 업종 기본값 검토표(v0, 코드의 `COMMITTEE_DEFAULTS` 와 같음). 분석기는 아직 코드 값을 읽는다 |

확정 사전 형식(한 줄에 법률 하나·업종 하나, 여러 업종이면 여러 줄):

```csv
law_name,sector,weight,common_law
개인정보 보호법,TECH,1
전자상거래 등에서의 소비자보호에 관한 법률,TECH,0.6
전자상거래 등에서의 소비자보호에 관한 법률,OTHER,0.4
```

- `common_law` 는 공통 법률 분류(LABOR · FAIR_TRADE · TAX · SME, 아니면 빈칸)를 사람이 보기 위한 칸이다. 분석기는 읽지 않는다.
- `sector` 는 15개 업종 코드(`billtrack.sectors.SECTOR_CODES`)만 쓴다. 틀린 코드는 무시된다.
- 확정 사전이 없으면 `sectors.SEED_DICTIONARY`(TECH 핵심 법률 5개 + 공통 법률)만 쓴다.
- 검토 순서: 초안을 법안 수가 많은 순으로 보고, `cumulative_coverage` 가 0.8 정도 될 때까지 우선 확정한다.
- v0 파일은 `python scripts/a10_dictionary.py --export` 로 만들었고, 커버리지는 `python scripts/a10_dictionary.py` 로 잰다(`docs/A10_DICTIONARY_REPORT.md`).
- 이 사전을 만들 때 A-02 정답 100건은 보지 않는다(평가가 부풀려지는 것을 막기 위해).
