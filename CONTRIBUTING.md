# 협업 가이드 (3인 팀: 브랜치 전략 · 작업 선택 · 리뷰)

## 1. 브랜치 전략 (3명용으로 줄인 Git Flow)

```
main      ─●──────────────●───────────  제출·발표용(항상 동작하는 버전). 태그: v0.1, v0.2 …
           \            /
develop    ──●──●──●──●──●──●──────────  통합 브랜치. 기능 브랜치는 여기로 PR
              \  /  \  /
feature/*      ●●    ●●                  작업 하나당 브랜치 하나
```

| 브랜치 | 규칙 |
|---|---|
| `main` | 직접 push 금지. `develop` → `main` PR 은 마일스톤(M1~M4) 끝에만, 팀원 1명 이상 승인 |
| `develop` | 직접 push 금지. 기능 브랜치 PR 로만 변경, CI(pytest·ruff) 통과 + 다른 팀원 1명 승인 |
| `feature/<ID>-<짧은설명>` | 작업 ID는 `docs/TASK_MENU.md` 기준. 예: `feature/D-05-notice-collector`, `feature/A-03-tfidf-baseline` |
| `hotfix/<설명>` | `main` 의 긴급 수정. `main` 과 `develop` 양쪽에 반영 |

- 브랜치는 `develop` 에서 따고, 작게(며칠 안에 끝나는 크기) 자주 PR 한다. 오래 두면 충돌이 커진다.
- 병합은 **Squash merge**(히스토리 단순화). PR 제목이 곧 커밋 메시지가 되므로 아래 형식을 지킨다.
- 커밋/PR 제목: `<type>(<작업ID>): <요약>` — type 은 `feat | fix | docs | test | refactor | chore`.
  예: `feat(D-05): 입법예고 수집기 추가`
- 리뷰: **내 PR 은 내가 승인하지 않는다.** 리뷰어는 돌아가며 지정(작성자 → 다음 사람). 24시간 안에 1차 응답을 목표로.

> 주의: GitHub **Free 플랜의 private 저장소는 브랜치 보호 규칙을 쓸 수 없습니다**
> (공식 문서: 보호 브랜치는 Free 에서 public 저장소만, private 은 Pro/Team/Enterprise).
> private 을 유지하면 위 "직접 push 금지"는 **팀 약속**으로 지키고, 보호가 꼭 필요하면 public 전환 또는 유료 플랜을 선택하세요.
> (public 으로 바꾸기 전에 팀원 이름·내부 메모 등 공개해도 되는지 확인)

## 2. 작업을 고르고 진행하는 법 (선택형)

1. `docs/TASK_MENU.md` 에서 작업 정의(범위·완료 기준·선행 작업)를 읽는다.
2. Notion 작업 보드에서 `미선택` 작업의 **담당자를 본인으로** 바꾸고 상태를 `진행 중` 으로 둔다(동시 최대 2개).
3. `develop` 에서 `feature/<ID>-…` 브랜치를 만들어 작업한다. 보드의 `브랜치/PR` 칸에 링크를 붙인다.
4. PR 템플릿의 체크리스트를 채운다 → 리뷰 → Squash merge → 보드 상태를 `완료`.
5. 막히면 `막힘` 으로 바꾸고 사유를 적는다(조용히 붙잡고 있지 않기).

점수 균형, 스네이크 드래프트, 미선택 작업 처리 규칙은 `docs/TASK_MENU.md` 의 "선택 규칙"을 따른다.
Notion 과 GitHub 의 자동 연동은 **Notion Business 플랜에서 PR 만 동기화**되는 것으로 공식 도움말에 안내되어 있어
(이슈는 제외) 이 팀은 보드 상태를 직접 갱신하는 방식을 기본으로 한다.

## 3. 비밀·보안 규칙 (반드시)

- **인증키는 절대 커밋하지 않는다.** `.env` 는 `.gitignore` 에 있다. 키는 팀원마다 **본인 것**을 발급(이용약관 제5조: 양도 금지).
- 키를 채팅·이슈·PR·스크린샷에 붙이지 않는다. 실수로 올렸다면 즉시 포털에서 재발급하고 git 히스토리 정리를 팀에 알린다.
- 코드는 로그에 키를 남기지 않도록 마스킹한다(`client.py`, 테스트 있음). 새 로깅을 추가할 때도 URL 전체를 찍지 않는다.
- 공공데이터를 화면·보고서에 쓸 때는 **출처 표시**(약관 제7조): 열린국회정보 Open API.
- 키가 필요한 테스트는 CI 에서 돌리지 않는다(`scripts/smoke_test.py` 는 로컬 수동).

## 4. 개발 환경

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env     # ASSEMBLY_API_KEY 에 본인 키 입력
pytest && ruff check .
python scripts/smoke_test.py       # 키가 있는 사람이 처음 1회
```

## 5. 완료의 정의 (Definition of Done)

- [ ] 작업 정의의 **완료 기준**을 만족한다(근거: 실행 결과·표·스크린샷 중 하나를 PR 에 첨부)
- [ ] `pytest`, `ruff check .` 통과, 새 로직에는 테스트가 있다
- [ ] 문서(README / docs)가 바뀐 동작과 맞는다
- [ ] 비밀키·개인정보·불필요한 대용량 파일이 없다
- [ ] 보고서에 쓸 수치는 출처(코드·쿼리·날짜)를 PR 에 남겼다
