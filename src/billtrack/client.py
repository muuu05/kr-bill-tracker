"""열린국회정보 Open API 클라이언트.

* 호출 간격 제한(서버 과부하 방지) · 지수 백오프 재시도 · 오류코드 분류
* 인증키는 로그와 예외 메시지에 남기지 않는다(마스킹)
* 페이지 수집 중 이상 징후를 감시한다
    - 기대한 행 수보다 적게 돌아오는 경우 (인증키 없이 호출하는 sample 모드가 대표적:
      2026-10-14 실측에서 pIndex/pSize 를 무시하고 항상 같은 5건을 돌려줌)
    - 같은 페이지가 반복되는 경우
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import Settings

log = logging.getLogger(__name__)

CODE_OK = "INFO-000"
CODE_NO_DATA = "INFO-200"

# 명세의 '메시지 설명' 표 기준 분류.
#   ERROR-290 인증키 무효 / 300 필수값 누락 / 310 서비스 없음 / 333 요청위치 정수 아님
#   ERROR-336 한 번에 최대 1,000건 / 337 일별 트래픽 초과 / 500 서버 오류 /
#   ERROR-600 DB 연결 오류 / 601 SQL 오류 / 990 인증서 폐기 / INFO-300 관리자에 의한 키 제한
RETRYABLE_CODES = frozenset({"ERROR-500", "ERROR-600", "ERROR-601"})
TRAFFIC_CODES = frozenset({"ERROR-337"})


class ApiError(Exception):
    """API 가 오류 코드를 돌려준 경우(재시도해도 소용없는 종류)."""

    def __init__(self, code: str, message: str, service: str = "") -> None:
        super().__init__(f"{service} {code}: {message}".strip())
        self.code = code
        self.message = message
        self.service = service


class RetryableApiError(ApiError):
    """서버 쪽 일시 오류로 보이는 코드(ERROR-500/600/601)."""


class TrafficLimitExceeded(ApiError):
    """ERROR-337: 트래픽 제한 초과. 오늘은 더 호출하지 말고 멈춘다."""


class ApiUnavailable(RuntimeError):
    """네트워크 오류·5xx·JSON 아님 등으로 재시도 한도까지 실패."""


class ApiHttpError(RuntimeError):
    """4xx 등 재시도해도 소용없는 HTTP 오류."""


class MalformedResponse(ValueError):
    """응답이 예상한 JSON 구조가 아님."""


class CallBudgetExceeded(RuntimeError):
    """한 번 실행에서 허용한 호출 수(DAILY_CALL_BUDGET)를 넘김."""


class PaginationAnomaly(RuntimeError):
    """페이지네이션이 기대대로 동작하지 않음(sample 모드, 같은 페이지 반복 등)."""


class _KeyMaskFilter(logging.Filter):
    """httpx 는 INFO 로그에 요청 URL(KEY 포함)을 남기므로, 로그 기록 시점에 키를 가린다."""

    _pattern = re.compile(r"(KEY=)[^&\s'\"]+")

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._pattern.sub(r"\1***", record.getMessage())
        record.args = None
        return True


def _install_key_mask() -> None:
    for name in ("httpx", "httpcore"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, _KeyMaskFilter) for f in logger.filters):
            logger.addFilter(_KeyMaskFilter())


class _Transient(Exception):
    """내부용: 재시도 대상 일시 오류."""


@dataclass(frozen=True)
class Page:
    rows: list[dict[str, Any]]
    total: int
    code: str = CODE_OK
    message: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _raise_for(service: str, code: str, message: str) -> None:
    if code in TRAFFIC_CODES:
        raise TrafficLimitExceeded(code, message, service)
    if code in RETRYABLE_CODES:
        raise RetryableApiError(code, message, service)
    raise ApiError(code, message, service)


def parse_payload(service: str, payload: Any) -> Page:
    """JSON 응답을 Page 로 변환한다.

    관찰된 두 가지 모양:
      정상/빈 결과  {"<SERVICE>": [{"head": [{"list_total_count": N}, {"RESULT": {...}}]},
                                   {"row": [...]}]}
      오류/데이터 없음  {"RESULT": {"CODE": "...", "MESSAGE": "..."}}
    """
    if not isinstance(payload, dict):
        raise MalformedResponse(f"{service}: JSON 객체가 아님 ({type(payload).__name__})")

    raw = payload
    body = payload.get(service)
    if body is None:
        result = payload.get("RESULT")
        if isinstance(result, dict):
            code = str(result.get("CODE") or "")
            message = str(result.get("MESSAGE") or "")
            if code in (CODE_NO_DATA, CODE_OK):
                return Page([], 0, code, message, raw)
            _raise_for(service, code or "UNKNOWN", message)
        raise MalformedResponse(f"{service}: 예상한 키가 없음 (keys={sorted(payload)[:8]})")
    if not isinstance(body, list):
        raise MalformedResponse(f"{service}: 본문이 목록이 아님 ({type(body).__name__})")

    total: int | None = None
    code, message = CODE_OK, ""
    rows: list[dict[str, Any]] = []
    for block in body:
        if not isinstance(block, dict):
            continue
        head = block.get("head")
        if isinstance(head, list):
            for item in head:
                if not isinstance(item, dict):
                    continue
                if "list_total_count" in item:
                    total = _to_int(item["list_total_count"])
                result = item.get("RESULT")
                if isinstance(result, dict):
                    code = str(result.get("CODE") or code)
                    message = str(result.get("MESSAGE") or "")
        body_rows = block.get("row")
        if isinstance(body_rows, list):
            rows.extend(r for r in body_rows if isinstance(r, dict))

    if code == CODE_NO_DATA:
        return Page([], 0, code, message, raw)
    if code != CODE_OK:
        _raise_for(service, code, message)
    return Page(rows, total if total is not None else len(rows), code, message, raw)


def _fingerprint(rows: list[dict[str, Any]]) -> str:
    blob = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class AssemblyClient:
    """동기 HTTP 클라이언트. 테스트에서는 transport/sleep/clock 을 주입한다."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        _install_key_mask()
        self._sleep = sleep
        self._clock = clock
        self._last_call: float | None = None
        self.calls = 0
        self._http = httpx.Client(
            base_url=settings.base_url.rstrip("/") + "/",
            timeout=settings.timeout,
            transport=transport,
            headers={"User-Agent": "billtrack/0.1 (student project)"},
        )
        if not settings.has_key:
            log.warning(
                "ASSEMBLY_API_KEY 가 없어 sample 모드로 호출합니다(항상 같은 5건, 페이지 이동 불가)."
            )

    # -- 수명 주기 -------------------------------------------------------------
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> AssemblyClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- 내부 도우미 -----------------------------------------------------------
    def _mask(self, text: str) -> str:
        key = self.settings.api_key
        if key:
            text = text.replace(key, "***")
        return re.sub(r"(KEY=)[^&\s'\"]+", r"\1***", text)

    def _check_budget(self) -> None:
        if self.calls >= self.settings.daily_call_budget:
            raise CallBudgetExceeded(
                f"호출 상한({self.settings.daily_call_budget}회)에 도달해 중단합니다"
            )

    def _throttle(self) -> None:
        interval = self.settings.request_interval
        if interval <= 0:
            return
        if self._last_call is not None:
            wait = self._last_call + interval - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._last_call = self._clock()

    def _request_once(self, service: str, params: dict[str, Any]) -> Page:
        self.calls += 1
        try:
            resp = self._http.get(service, params=params)
        except httpx.TransportError as exc:
            raise _Transient(type(exc).__name__) from None
        if resp.status_code >= 500:
            raise _Transient(f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise ApiHttpError(f"{service}: HTTP {resp.status_code}")
        try:
            payload = resp.json()
        except ValueError:
            raise _Transient("JSON 이 아닌 응답") from None
        return parse_payload(service, payload)

    # -- 공개 API --------------------------------------------------------------
    def fetch_page(
        self, service: str, page: int = 1, page_size: int | None = None, **filters: Any
    ) -> Page:
        """한 페이지를 가져온다. 일시 오류는 지수 백오프로 재시도한다."""
        size = page_size or self.settings.page_size
        params: dict[str, Any] = {"Type": "json", "pIndex": page, "pSize": size}
        params.update({k: v for k, v in filters.items() if v is not None})
        if self.settings.api_key:
            params["KEY"] = self.settings.api_key

        attempt = 0
        while True:
            self._check_budget()
            self._throttle()
            try:
                return self._request_once(service, params)
            except _Transient as exc:
                attempt += 1
                if attempt > self.settings.max_retries:
                    raise ApiUnavailable(
                        f"{service}: 재시도 {self.settings.max_retries}회 후에도 실패 ({exc})"
                    ) from None
                reason = str(exc)
            except RetryableApiError as exc:
                attempt += 1
                if attempt > self.settings.max_retries:
                    raise
                reason = str(exc)
            delay = min(30.0, 2.0**attempt)
            log.warning(
                "재시도 %d/%d (%s, %s) %.0f초 후",
                attempt,
                self.settings.max_retries,
                service,
                self._mask(reason),
                delay,
            )
            self._sleep(delay)

    def iter_pages(
        self,
        service: str,
        *,
        page_size: int | None = None,
        start_page: int = 1,
        max_pages: int | None = None,
        **filters: Any,
    ) -> Iterator[Page]:
        """페이지를 순서대로 돌려준다. 이상 징후가 보이면 PaginationAnomaly 로 멈춘다."""
        size = page_size or self.settings.page_size
        page_no = start_page
        fetched = 0
        previous: str | None = None
        while True:
            page = self.fetch_page(service, page_no, size, **filters)
            if not page.rows:
                return
            expected = min(size, max(page.total - (page_no - 1) * size, 0))
            if len(page.rows) < expected:
                raise PaginationAnomaly(
                    f"{service} {page_no}페이지: 응답 {len(page.rows)}행 < 기대 {expected}행 "
                    f"(전체 {page.total}건). 인증키 없이(sample 모드) 호출했거나 서버가 "
                    "pSize 를 무시하고 있을 수 있습니다."
                )
            fingerprint = _fingerprint(page.rows)
            if fingerprint == previous:
                raise PaginationAnomaly(
                    f"{service} {page_no}페이지가 직전 페이지와 동일합니다(pIndex 무시 의심)."
                )
            previous = fingerprint
            yield page
            fetched += 1
            if max_pages is not None and fetched >= max_pages:
                return
            if page_no * size >= page.total:
                return
            page_no += 1

    def iter_rows(self, service: str, **kwargs: Any) -> Iterator[dict[str, Any]]:
        for page in self.iter_pages(service, **kwargs):
            yield from page.rows
