#!/usr/bin/env bash
# 이 폴더를 GitHub 저장소로 올린다(본인 PC에서 1회 실행). main 과 develop 브랜치를 만든다.
#
# 방법 A) GitHub CLI(gh)로 저장소까지 자동 생성 — 먼저 `gh auth login`
#     bash scripts/bootstrap_github.sh kr-bill-tracker
# 방법 B) 웹에서 '빈 저장소'(README·.gitignore·license 모두 체크 해제)를 만든 뒤 주소를 넘김
#     REMOTE_URL=https://github.com/<아이디>/kr-bill-tracker.git bash scripts/bootstrap_github.sh
#
# 커밋 작성자는 본인의 git 설정(user.name / user.email)을 따른다.
set -euo pipefail
NAME="${1:-kr-bill-tracker}"
cd "$(dirname "$0")/.."

if [ -f .env ]; then echo ".env 는 .gitignore 로 제외됩니다(커밋되지 않음)."; fi
if [ ! -d .git ]; then git init -q -b main; fi
git add -A
if git diff --cached --quiet; then echo "커밋할 변경이 없습니다."; else
  git commit -q -m "chore: import billtrack prototype (collector, alerts, docs)"
fi
git branch -M main
git show-ref --verify --quiet refs/heads/develop || git branch develop main

if [ -n "${REMOTE_URL:-}" ]; then
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "$REMOTE_URL"
  git push -u origin main develop
else
  command -v gh >/dev/null || { echo "gh(GitHub CLI)가 없습니다. 방법 B(REMOTE_URL)를 쓰세요."; exit 1; }
  gh repo create "$NAME" --private --source=. --remote=origin --push
  git push -u origin develop
fi
echo "완료. 다음: GitHub 설정에서 기본 브랜치를 develop 으로 바꾸고 팀원을 초대하세요(CONTRIBUTING.md 참고)."
