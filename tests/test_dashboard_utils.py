from billtrack.dashboard_utils import change_lines, parse_terms, progress


def test_parse_terms():
    assert parse_terms("인공지능, AI\n개인정보,, AI ") == ["인공지능", "AI", "개인정보"]
    assert parse_terms("") == [] and parse_terms(None) == []


def test_progress_last_done_step_with_result():
    steps = [
        {"label": "발의·제출", "done": True, "result": None},
        {"label": "소관위 처리", "done": True, "result": "대안가결"},
        {"label": "본회의 의결", "done": False, "result": None},
        {"label": "공포", "done": False, "result": None},
    ]
    assert progress(steps) == (0.5, "소관위 처리 (대안가결)")
    assert progress([]) == (0.0, "정보 없음")
    assert progress([{"label": "x", "done": False}]) == (0.0, "정보 없음")


def test_change_lines_truncates():
    changed = {f"F{i}": ["a", "b"] for i in range(8)}
    lines = change_lines(changed, limit=3)
    assert lines[:1] == ["F0: a → b"] and lines[-1] == "… 외 5개 필드"
    assert change_lines({"X": [None, "y" * 40]}) == ["X: ∅ → " + "y" * 29 + "…"]
