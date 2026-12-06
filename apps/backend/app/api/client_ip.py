"""Client IP extraction helper for requests routed behind AWS ALB."""

import ipaddress

from fastapi import Request


def _normalize_ip(raw_ip: str | None) -> str | None:
    """Validate and canonicalize IPv4/IPv6 strings so equivalent IPv6 forms share one bucket."""
    if not raw_ip:
        return None
    candidate = raw_ip.strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def extract_client_ip(request: Request) -> str | None:
    """Extract the ALB-appended client IP (rightmost hop across all X-Forwarded-For headers).

    AWS ALB appends the true client IP at the right end of X-Forwarded-For; using getlist()
    and taking the rightmost valid IP prevents spoofing via leftmost entries or split headers.
    """
    xff_values = request.headers.getlist("x-forwarded-for")
    if xff_values:
        hops = [
            hop.strip()
            for header_val in xff_values
            for hop in header_val.split(",")
            if hop.strip()
        ]
        if hops:
            normalized = _normalize_ip(hops[-1])
            if normalized is not None:
                return normalized
    peer_host = request.client.host if request.client else None
    return _normalize_ip(peer_host) or peer_host
