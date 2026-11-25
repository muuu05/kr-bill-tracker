"""D-09 보완: 노트북용 '밀린 수집 따라잡기'. 로그인할 때 떠서 한 시간마다 밀린 작업이 있으면 돌린다.

시연 노트북에서는 Windows 작업 스케줄러가 띄운 프로세스가 결과 코드 0 만 남기고 아무 일도 하지 못했다
(powershell · cmd · python 모두, docs/OPERATIONS.md '11/23 장애 기록'). 그래서 시작프로그램(로그인 때
탐색기가 띄움)에서 이 스크립트를 띄운다. 노트북이 꺼져 있던 동안 밀린 작업은 켜진 뒤 따라잡는다.

    python scripts/catchup.py                         # 한 번 확인하고 끝
    pythonw scripts/catchup.py --loop --delay 120     # 계속 떠 있으면서 한 시간마다 확인(시작프로그램용)

실행 기준: 마지막 성공(ok · partial)이 daily 20시간, weekly 7일보다 오래됐으면 실행.
health 판정 기준(daily 36시간, weekly 8일)보다 이르게 잡아 health 오류가 나기 전에 따라잡는다.
로그: logs/jobs/catchup.log, 각 작업 출력은 logs/jobs/<작업>.log (UTF-8)
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from billtrack.config import Settings
from billtrack.db import make_engine
from billtrack.models import SyncRun

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs" / "jobs"
DUE = {"weekly": timedelta(days=7), "daily": timedelta(hours=20)}  # 실행 순서: weekly → daily
SUCCESS = ("ok", "partial")
log = logging.getLogger("catchup")


def due_jobs(last: dict[str, datetime | None], now: datetime) -> list[str]:
    """마지막 성공 시각(UTC) → 지금 돌려야 할 작업. 성공 기록이 없으면 밀린 것으로 본다."""
    return [k for k, gap in DUE.items() if last.get(k) is None or now - last[k] > gap]


def last_success(database_url: str) -> dict[str, datetime | None]:
    out: dict[str, datetime | None] = {k: None for k in DUE}
    engine = make_engine(database_url)
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                select(SyncRun.kind, SyncRun.finished_at).where(SyncRun.status.in_(SUCCESS))
            ).all()
    finally:
        engine.dispose()
    for kind, finished in rows:
        if kind in out and finished is not None and (out[kind] is None or finished > out[kind]):
            out[kind] = finished
    return out


def run_job(kind: str) -> int:
    """`python -m billtrack <kind>` 을 창 없이 실행하고 출력을 logs/jobs/<kind>.log 에 붙인다."""
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":  # 출력을 받으려면 콘솔용 python.exe 로
        py = py.with_name("python.exe")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with (LOG_DIR / f"{kind}.log").open("a", encoding="utf-8") as f:
        f.write(f"==== {datetime.now():%Y-%m-%dT%H:%M:%S} start {kind} (catchup)\n")
        f.flush()
        code = subprocess.call(
            [str(py), "-m", "billtrack", kind],
            cwd=ROOT,
            stdout=f,
            stderr=subprocess.STDOUT,
            env=env,
            creationflags=flags,
        )
        f.write(f"==== {datetime.now():%Y-%m-%dT%H:%M:%S} end {kind} exit={code}\n")
    return code


def check_once(settings: Settings) -> int:
    now = datetime.now(timezone.utc).replace(tzinfo=None)  # sync_runs 는 UTC(시간대 정보 없음)
    try:
        last = last_success(settings.database_url)
    except Exception:
        log.exception("sync_runs 를 읽지 못함")
        return 1
    jobs = due_jobs(last, now)
    shown = {k: v.isoformat(timespec="minutes") if v else None for k, v in last.items()}
    log.info("마지막 성공(UTC) %s → 실행 %s", shown, jobs or "없음")
    worst = 0
    for kind in jobs:
        try:
            code = run_job(kind)
        except (
            Exception
        ):  # 로그 파일·파이썬 실행 실패 등. 다음 작업과 다음 주기는 계속한다(#44 리뷰)
            log.exception("%s 실행 중 오류", kind)
            code = 1
        log.info("%s 끝 exit=%s", kind, code)
        worst = max(worst, code)
    return worst


def run_loop(settings: Settings, interval: int, delay: int = 0, rounds: int | None = None) -> None:
    """delay 초 기다린 뒤 interval 초마다 check_once. 한 번이 실패해도 다음 주기는 계속 확인한다.

    rounds 는 테스트용(None 이면 끝없이).
    """
    time.sleep(delay)
    done = 0
    while rounds is None or done < rounds:
        try:
            check_once(settings)
        except Exception:  # 예상 못 한 오류로 상주 프로세스가 죽지 않게(#44 리뷰)
            log.exception("확인 중 예상하지 못한 오류(다음 주기에 다시 확인)")
        done += 1
        if rounds is None or done < rounds:
            time.sleep(interval)


def hold_lock():
    """두 개가 동시에 뜨지 않게 잠금 파일을 잡는다. 이미 잡혀 있으면 None."""
    f = (LOG_DIR / "catchup.lock").open("a")
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--loop", action="store_true", help="계속 떠 있으면서 주기적으로 확인")
    parser.add_argument("--interval", type=int, default=3600, help="확인 간격(초)")
    parser.add_argument(
        "--delay", type=int, default=0, help="첫 확인 전 대기(초, 로그인 직후 네트워크 대기)"
    )
    args = parser.parse_args()

    os.chdir(ROOT)  # .env 와 상대 경로 DB 를 저장소 기준으로
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        logging.FileHandler(LOG_DIR / "catchup.log", encoding="utf-8")
    ]
    if sys.stderr is not None:  # pythonw 에는 콘솔이 없다
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers
    )
    settings = Settings.from_env()

    if not args.loop:
        return check_once(settings)

    lock = hold_lock()
    if lock is None:
        log.info("이미 실행 중이라 끝냄")
        return 0
    log.info("시작(pid %s, %s초마다 확인)", os.getpid(), args.interval)
    run_loop(settings, args.interval, args.delay)
    return 0


if __name__ == "__main__":
    sys.exit(main())
