"""합성 데이터로 열린국회정보 Open API 를 흉내 내는 가짜 서버 (httpx.MockTransport 용).

※ 합성 데이터입니다. 응답의 '봉투' 구조와 오류코드는 개발 중 실제 호출에서 관찰한 것에
   근거하지만, 행(row)의 필드는 테스트용으로 만든 것이며 실제 ALLBILLV2 의 필드 목록과 다릅니다.
   실제 응답 샘플은 `billtrack inspect --save tests/fixtures/real` 로 캡처해 추가하세요.

관찰에 근거한 동작 (2026-10-14):
  * 인증키가 없으면 pIndex/pSize 를 무시하고 항상 첫 5건을 돌려준다(list_total_count 는 실제 전체 건수)
  * 결과가 없으면 {"RESULT": {"CODE": "INFO-200", ...}}
  * ERACO 누락은 ERROR-300, 잘못된 키는 ERROR-290 (메시지 문구는 합성)
  * ALLBILLV2 기본 정렬은 BILL_NO 내림차순
"""

from __future__ import annotations

from typing import Any

import httpx

VALID_KEY = "TESTKEY-0123456789"
SCI = "과학기술정보방송통신위원회"
LAW = "법제사법위원회"


def make_bill(
    n: int,
    *,
    committee: str | None = SCI,
    prefix: str = "PRC",
    bill_no: int | None = None,
    **extra: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "BILL_ID": f"{prefix}_T{n:07d}",
        "BILL_NO": str(bill_no if bill_no is not None else 2200000 + n),
        "BILL_NAME": f"테스트 법률안 {n}",
        "JRCMIT_NM": committee,
        "PPSR_KND": "의원",
        "ERACO": "제22대",
        "SYNTH_STATUS": "접수",
    }
    row.update(extra)
    return row


def envelope(service: str, total: int, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        service: [
            {
                "head": [
                    {"list_total_count": total},
                    {"RESULT": {"CODE": "INFO-000", "MESSAGE": "정상 처리되었습니다."}},
                ]
            },
            {"row": rows},
        ]
    }


def result_only(code: str, message: str) -> dict[str, Any]:
    return {"RESULT": {"CODE": code, "MESSAGE": message}}


class FakeAssembly:
    def __init__(
        self,
        bills: list[dict[str, Any]] | None = None,
        summaries: dict[str, list[dict[str, Any]]] | None = None,
    ) -> None:
        self.bills = list(bills or [])
        self.summaries = dict(summaries or {})  # BILL_NO -> BPMBILLSUMMARY 행 목록
        self.requests: list[httpx.Request] = []
        self.valid_key = VALID_KEY
        self.ignore_pindex = False
        self._failures: list[str] = []
        self._failures_at: dict[int, str] = {}

    # -- 도우미 ---------------------------------------------------------------
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def queue_failure(self, kind: str, times: int = 1) -> None:
        """다음 요청 `times`번을 실패시킨다.

        kind: http500 | http404 | timeout | html | error600 | error337 | error290
        """
        self._failures.extend([kind] * times)

    def fail_at(self, request_index: int, kind: str) -> None:
        """0부터 세는 n번째 요청을 실패시킨다."""
        self._failures_at[request_index] = kind

    def params(self, index: int = -1) -> dict[str, str]:
        return dict(self.requests[index].url.params)

    def services(self) -> list[str]:
        return [r.url.path.rsplit("/", 1)[-1] for r in self.requests]

    # -- 처리 -----------------------------------------------------------------
    def _json(self, payload: dict[str, Any], status: int = 200) -> httpx.Response:
        return httpx.Response(status, json=payload)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        at = self._failures_at.pop(len(self.requests) - 1, None)
        if at is not None:
            self._failures.insert(0, at)
        if self._failures:
            kind = self._failures.pop(0)
            if kind == "http500":
                return httpx.Response(500, text="Internal Server Error")
            if kind == "http404":
                return httpx.Response(404, text="Not Found")
            if kind == "timeout":
                raise httpx.ConnectTimeout("timeout", request=request)
            if kind == "html":
                return httpx.Response(200, text="<html>점검 중</html>")
            if kind == "error600":
                return self._json(result_only("ERROR-600", "DB 연결 오류(합성)"))
            if kind == "error337":
                return self._json(result_only("ERROR-337", "일별 트래픽 제한 초과(합성)"))
            if kind == "error290":
                return self._json(result_only("ERROR-290", "인증키가 유효하지 않습니다(합성)"))
            raise AssertionError(f"알 수 없는 실패 종류: {kind}")

        service = request.url.path.rsplit("/", 1)[-1]
        params = dict(request.url.params)
        key = params.get("KEY")
        sample_mode = key is None
        if key is not None and key != self.valid_key:
            return self._json(result_only("ERROR-290", "인증키가 유효하지 않습니다(합성)"))

        if service == "ALLBILLV2":
            return self._allbill(params, sample_mode)
        if service == "BPMBILLSUMMARY":
            return self._summary(params)
        return self._json(result_only("ERROR-310", "해당하는 서비스를 찾을 수 없습니다(합성)"))

    def _allbill(self, params: dict[str, str], sample_mode: bool) -> httpx.Response:
        if "ERACO" not in params:
            return self._json(result_only("ERROR-300", "필수 값이 누락되어 있습니다(합성)"))
        rows = [b for b in self.bills if b.get("ERACO") == params["ERACO"]]
        if "JRCMIT_NM" in params:  # 부분 일치(관찰: 선택 필터는 LIKE 검색)
            rows = [b for b in rows if params["JRCMIT_NM"] in (b.get("JRCMIT_NM") or "")]
        if "BILL_NO" in params:
            rows = [b for b in rows if b.get("BILL_NO") == params["BILL_NO"]]
        rows.sort(key=lambda b: (b["BILL_NO"], b.get("BILL_ID", "")), reverse=True)
        total = len(rows)
        if total == 0:
            return self._json(result_only("INFO-200", "해당하는 데이터가 없습니다."))
        if sample_mode:
            page_rows = rows[:5]
        else:
            size = int(params.get("pSize", 100))
            index = 1 if self.ignore_pindex else int(params.get("pIndex", 1))
            page_rows = rows[(index - 1) * size : index * size]
        if not page_rows:
            return self._json(result_only("INFO-200", "해당하는 데이터가 없습니다."))
        return self._json(envelope("ALLBILLV2", total, page_rows))

    def _summary(self, params: dict[str, str]) -> httpx.Response:
        if "BILL_NO" not in params:
            return self._json(result_only("ERROR-300", "필수 값이 누락되어 있습니다(합성)"))
        rows = self.summaries.get(params["BILL_NO"], [])
        if not rows:
            return self._json(result_only("INFO-200", "해당하는 데이터가 없습니다."))
        return self._json(envelope("BPMBILLSUMMARY", len(rows), rows))


def summary_row(bill: dict[str, Any], text: str | None) -> dict[str, Any]:
    return {
        "BILL_NO": bill["BILL_NO"],
        "BILL_NAME": bill["BILL_NAME"],
        "BILL_ID": bill["BILL_ID"],
        "SUMMARY": text,
        "AGE": "22",
    }
