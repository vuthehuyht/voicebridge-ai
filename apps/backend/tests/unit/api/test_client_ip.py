"""Unit tests for ALB client IP extraction helper (app.api.client_ip)."""

from types import SimpleNamespace
from typing import cast

from fastapi import Request

from app.api.client_ip import extract_client_ip


class _HeadersStub:
    def __init__(self, xff_values: list[str]) -> None:
        self._xff_values = xff_values

    def getlist(self, name: str) -> list[str]:
        return self._xff_values if name.lower() == "x-forwarded-for" else []


def _make_request(xff_values: list[str], client_host: str | None) -> Request:
    client = SimpleNamespace(host=client_host) if client_host is not None else None
    return cast(Request, SimpleNamespace(headers=_HeadersStub(xff_values), client=client))


def test_extract_client_ip_uses_rightmost_hop_across_split_headers() -> None:
    req = _make_request(
        ["10.0.0.1, 198.51.100.1", "203.0.113.9, 2001:0db8:0000:0000:0000:0000:0000:0001"],
        "127.0.0.1",
    )
    assert extract_client_ip(req) == "2001:db8::1"


def test_extract_client_ip_falls_back_to_peer_host_when_xff_invalid_or_missing() -> None:
    invalid_xff = _make_request(["not-an-ip"], "192.0.2.55")
    assert extract_client_ip(invalid_xff) == "192.0.2.55"

    no_xff = _make_request([], "2001:0db8::0002")
    assert extract_client_ip(no_xff) == "2001:db8::2"


def test_extract_client_ip_returns_none_when_no_xff_and_no_client() -> None:
    req = _make_request([], None)
    assert extract_client_ip(req) is None
