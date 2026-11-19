"""저장소의 모든 .py 가 쓰는 외부 라이브러리가 pyproject.toml 에 선언돼 있는지 검사한다.

CI 는 테스트가 import 하는 파일만 실행하므로, 선언 안 된 라이브러리(예: requests)를 쓰는 스크립트는
CI 를 통과해도 새로 설치한 환경에서 바로 ImportError 가 난다. 이 테스트가 그 틈을 막는다.
"""

from __future__ import annotations

import ast
import importlib
import pkgutil
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "venv", "build", "dist", "node_modules", "fixtures", "__pycache__"}
LOCAL = {"billtrack", "tests", "fake_api", "conftest"}
# import 이름과 배포 이름이 다른 것
DIST_NAME = {
    "dotenv": "python-dotenv",
    "sqlalchemy": "sqlalchemy",
    "yaml": "pyyaml",
    "sklearn": "scikit-learn",  # A-06 군집화(선택 의존성 clustering)
}
# 다른 선언 라이브러리를 설치하면 함께 설치되는 것(직접 선언하지 않아도 됨)
TRANSITIVE = {"pydantic": "fastapi"}
# 알고 있지만 아직 고치지 않은 예외. 고치면 여기서 지워야 테스트가 통과한다(아래 두 번째 테스트).
# 루트의 예전 d05_collector.py 는 D-05 재작업(#26)에서 src/billtrack 로 옮기며 httpx 로 바뀐다.
# 어느 PR 이 먼저 병합되든 통과하도록, 그 파일이 남아 있을 때만 예외로 둔다.
KNOWN_UNDECLARED = (
    {"requests": "d05_collector.py: D-05 재작업에서 공통 클라이언트(httpx)로 교체 예정"}
    if (ROOT / "d05_collector.py").exists()
    else {}
)


def _python_files() -> list[Path]:
    return [
        p
        for p in ROOT.rglob("*.py")
        if not any(
            part in SKIP_DIRS or part.startswith(".") for part in p.relative_to(ROOT).parts[:-1]
        )
    ]


def _imports(path: Path) -> set[str]:
    # utf-8-sig: 윈도우 편집기가 붙이는 BOM(U+FEFF)을 벗긴다. 파이썬은 BOM 이 있어도 실행되지만 ast.parse 는 실패한다.
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def _declared() -> set[str]:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    deps = re.findall(r'"([A-Za-z0-9_.\-]+)\s*(?:\[[^\]]*\])?\s*(?:[<>=!~][^"]*)?"', text)
    return {d.lower().replace("_", "-") for d in deps}


def _third_party_usage() -> dict[str, list[str]]:
    stdlib = set(sys.stdlib_module_names)
    # 저장소 안의 모듈·폴더 이름(scripts, dashboard 등)은 외부 라이브러리가 아님
    local = (
        LOCAL
        | {p.stem for p in _python_files()}
        | {p.name for p in ROOT.iterdir() if p.is_dir() and not p.name.startswith(".")}
    )
    used: dict[str, list[str]] = {}
    for path in _python_files():
        for name in _imports(path):
            if name in stdlib or name in local or name == "__future__":
                continue
            used.setdefault(name, []).append(str(path.relative_to(ROOT)))
    return used


def test_every_third_party_import_is_declared():
    declared = _declared()
    missing = {
        name: files
        for name, files in _third_party_usage().items()
        if DIST_NAME.get(name.lower(), name.lower()).replace("_", "-") not in declared
        and name not in KNOWN_UNDECLARED
        and TRANSITIVE.get(name) not in declared
    }
    assert not missing, f"pyproject.toml 에 선언되지 않은 라이브러리: {missing}"


def test_known_exceptions_are_still_needed():
    stale = set(KNOWN_UNDECLARED) - set(_third_party_usage())
    assert not stale, f"이제 쓰지 않으니 KNOWN_UNDECLARED 에서 지우세요: {stale}"


def test_every_package_module_imports():
    import billtrack

    for mod in pkgutil.iter_modules(billtrack.__path__):
        if mod.name == "__main__":  # import 하면 CLI 가 실행됨
            continue
        if mod.name == "api":
            pytest.importorskip("fastapi")
        importlib.import_module(f"billtrack.{mod.name}")
