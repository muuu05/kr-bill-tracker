"""docs/tasks.json -> docs/TASK_MENU.md 생성. 작업 목록을 고치면 이 스크립트를 다시 실행한다.

python scripts/gen_task_menu.py
"""

from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POINTS = {"S": 1, "M": 2, "L": 3}
TRACK_ORDER = ["공통", "데이터·백엔드", "AI·평가", "시각화·프론트", "보고서·발표"]
BUNDLES = OrderedDict(
    {
        "번들 A (데이터·백엔드 중심)": [
            "D-01",
            "D-02",
            "D-03",
            "D-04",
            "D-05",
            "D-07",
            "D-09",
            "D-10",
            "D-11",
            "D-12",
            "D-13",
            "R-02",
            "R-06",
        ],
        "번들 B (AI·평가 중심)": [
            "A-01",
            "A-02",
            "A-03",
            "A-04",
            "A-05",
            "A-06",
            "A-07",
            "A-09",
            "A-10",
            "A-11",
            "A-12",
            "R-03",
        ],
        "번들 C (시각화·발표 중심)": [
            "V-01",
            "V-02",
            "V-03",
            "V-04",
            "V-05",
            "V-06",
            "V-07",
            "R-01",
            "R-04",
            "R-05",
            "R-08",
        ],
    }
)


def main() -> None:
    tasks = json.loads((ROOT / "docs/tasks.json").read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in tasks}
    pts = lambda ids: sum(POINTS[by_id[i]["size"]] for i in ids)  # noqa: E731
    core = [t for t in tasks if t["track"] != "공통" and t["core"]]
    optional = [t for t in tasks if t["track"] != "공통" and not t["core"]]
    total = sum(POINTS[t["size"]] for t in core)

    out = [
        "# 작업 메뉴 (3명이 골라 가는 방식)",
        "",
        "> 이 파일은 `docs/tasks.json` 에서 자동 생성됩니다(`python scripts/gen_task_menu.py`).",
        "> 실시간 진행 상태는 Notion 작업 보드에서 관리하고, 여기는 작업의 정의(범위·완료 기준)의 기준 문서입니다.",
        "",
        "## 선택 규칙",
        "",
        "1. 크기: S=1점, M=2점, L=3점. 필수(core) 작업 합계 "
        f"**{total}점**, 1인당 목표 약 **{total / 3:.0f}점**(±2점).",
        "2. 고르는 방법: Notion 보드에서 `미선택` 작업의 담당자를 본인으로 바꾼다. "
        "처음 한 번은 **스네이크 드래프트**(A→B→C→C→B→A…)로 2라운드 고른 뒤 자유롭게 고른다.",
        "3. 동시에 `진행 중`인 작업은 사람당 최대 2개. 끝내거나 `막힘`으로 바꿔야 새로 가져간다.",
        "4. 선행 작업(`depends`)이 끝나지 않았어도 고를 수는 있지만, 시작은 선행 완료 후에 한다.",
        "5. 한 트랙에만 몰리지 않도록 **보고서에서 자기 작업을 설명할 수 있어야** 한다 "
        "(개별 기여 평가 방식은 확인하지 못했으므로 교수 안내를 따른다).",
        "6. 끝까지 아무도 고르지 않은 필수 작업은 마감 7일 전에 현재 점수가 가장 낮은 사람이 가져간다. "
        "선택(optional) 작업은 시간이 남을 때만 한다.",
        "7. 작업을 포기하거나 넘길 때는 Notion 보드에 사유를 남기고 `미선택`으로 되돌린다.",
        "",
        "마일스톤(주 단위, 제출일에서 역산해 조정): "
        "**M1** 환경·필드 확정 → **M2** 수집·전처리·기준선 → **M3** AI·시각화 통합 → **M4** 보고서·발표·리허설.",
        "",
        "## 과제 요구조건 매핑",
        "",
        "① Open API 활용 · ② 데이터 전처리 · ③ AI 알고리즘 · ④ 결과 시각화 · ⑤ 최종 보고서(한글)+발표자료(ppt)",
        "",
    ]
    for track in TRACK_ORDER:
        rows = [t for t in tasks if t["track"] == track]
        sub = sum(POINTS[t["size"]] for t in rows if t["core"])
        out += [f"## {track}" + ("" if track == "공통" else f" (필수 {sub}점)"), ""]
        out += [
            "| ID | 작업 | 크기 | 요구 | 선행 | 필요 역량 | 완료 기준 |",
            "|---|---|---|---|---|---|---|",
        ]
        for t in rows:
            title = (
                t["title"]
                + (" _(선택)_" if not t["core"] else "")
                + (" _(여럿이 나눠 가능)_" if t["shareable"] else "")
            )
            out.append(
                f"| {t['id']} | {title} | {t['size']} | {t['req']} | {t['depends'] or '-'} | {t['needs']} | {t['done']} |"
            )
        out.append("")

    out += [
        "## 추천 조합 예시 (강요 아님)",
        "",
        "고르기 어려우면 아래 중 하나를 통째로 가져가도 된다. 세 번들을 합치면 필수 작업이 정확히 한 번씩 덮인다.",
        "",
        "| 번들 | 포함 작업 | 점수 |",
        "|---|---|---|",
    ]
    for name, ids in BUNDLES.items():
        out.append(f"| {name} | {', '.join(ids)} | {pts(ids)} |")
    covered = {i for ids in BUNDLES.values() for i in ids}
    missing = [t["id"] for t in core if t["id"] not in covered]
    assert not missing, f"번들에 빠진 필수 작업: {missing}"
    out += [
        "",
        "번들 점수는 2026-11-10 방향 전환(영향 분석 작업 추가) 뒤로 서로 다르다. "
        "실제 배분은 Notion 작업 보드의 담당자 기준으로 1인당 목표 점수에 맞춘다.",
        "",
        "공통 작업(ALL-01~03)은 별도로 모두가 한다. "
        "제안서에서 각자 낸 안의 성격(김병무: 법률 조력 AI, 정여원: 보고서 RAG, 파란드: 시각화)을 "
        "참고해 비슷한 번들을 고르면 자연스럽지만, 바꿔 가져도 된다.",
        "",
        f"선택(optional) 작업: {', '.join(t['id'] for t in optional)}",
        "",
    ]
    (ROOT / "docs/TASK_MENU.md").write_text("\n".join(out), encoding="utf-8")
    print("wrote docs/TASK_MENU.md; core points", total, {k: pts(v) for k, v in BUNDLES.items()})


if __name__ == "__main__":
    main()
