"""VietQR EMVCo / NAPAS 247 QR payload builder, offline renderer, and SePay webhook parser."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import segno

from app.core.exceptions import (
    InvalidWebhookPayloadException,
    MalformedWebhookEventException,
    UnauthorizedException,
    WebhookSigningSecretNotConfiguredException,
)

TX_CODE_WORD_RE = re.compile(r"\b(TR\d{6})\b", re.IGNORECASE)
# Banks glue the memo to other text ("CKTR123456"); still require exactly six digits so a
# longer number (TR1234567, bank refs) never yields another Host's code.
TX_CODE_ANY_RE = re.compile(r"(TR\d{6})(?!\d)", re.IGNORECASE)

_NAPAS_AID = "A000000727"
_NAPAS_SERVICE_ACCOUNT = "QRIBFTTA"
_VND_CURRENCY_CODE = "704"


def _tlv(tag: str, value: str) -> str:
    """Encode one EMVCo Tag-Length-Value segment."""
    return f"{tag}{len(value):02d}{value}"


def crc16_ccitt_false(payload: str) -> str:
    """Compute 4-char uppercase hex CRC-16/CCITT-FALSE checksum for EMVCo QR strings."""
    crc = 0xFFFF
    for byte in payload.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def build_vietqr_payload(
    *,
    bank_bin: str,
    account_number: str,
    amount_vnd: int,
    tx_code: str,
) -> str:
    """Build a dynamic EMVCo / NAPAS 247 VietQR string for fast bank transfer (QRIBFTTA)."""
    beneficiary = _tlv("00", bank_bin.strip()) + _tlv("01", account_number.strip())
    consumer_account = (
        _tlv("00", _NAPAS_AID)
        + _tlv("01", beneficiary)
        + _tlv("02", _NAPAS_SERVICE_ACCOUNT)
    )
    additional_data = _tlv("08", tx_code.strip().upper())

    body = "".join(
        [
            _tlv("00", "01"),
            _tlv("01", "12"),  # Dynamic QR (one-time amount & reference)
            _tlv("38", consumer_account),
            _tlv("53", _VND_CURRENCY_CODE),
            _tlv("54", str(max(0, int(amount_vnd)))),
            _tlv("58", "VN"),
            _tlv("62", additional_data),
            "6304",
        ]
    )
    return f"{body}{crc16_ccitt_false(body)}"


def _render_png_bytes(qr_payload: str) -> bytes:
    qr = segno.make(qr_payload, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=6, border=2)
    return buf.getvalue()


async def render_vietqr_data_url(qr_payload: str) -> str:
    """Render a VietQR payload as an inline PNG base64 data URL off the event loop."""
    png_bytes = await asyncio.to_thread(_render_png_bytes, qr_payload)
    encoded = base64.b64encode(png_bytes).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def extract_tx_code(content: str | None, code: str | None = None) -> str | None:
    """Extract canonical ``TRxxxxxx`` reconciliation code from SePay ``code`` or ``content``."""
    for candidate in (code, content):
        if not candidate:
            continue
        match = TX_CODE_WORD_RE.search(candidate) or TX_CODE_ANY_RE.search(candidate)
        if match:
            return match.group(1).upper()
    return None


@dataclass(frozen=True, slots=True)
class SepayWebhookEvent:
    """Normalized SePay IPN transaction event."""

    sepay_id: str | None
    gateway: str | None
    transfer_type: str
    transfer_amount: int
    content: str
    code: str | None
    reference_code: str | None
    tx_code: str | None


def _constant_time_equal(provided: str, expected: str) -> bool:
    # compare_digest rejects non-ASCII str with TypeError (a 500); compare bytes instead.
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def verify_sepay_webhook_auth(
    *,
    raw_body: bytes,
    authorization: str | None,
    signature: str | None,
    api_key: str | None,
    webhook_secret: str | None,
    env: str,
) -> None:
    """Verify SePay Apikey header and/or HMAC-SHA256 body signature (fail-closed outside local)."""
    clean_api_key = (api_key or "").strip()
    clean_secret = (webhook_secret or "").strip()
    if not clean_api_key and not clean_secret:
        if env in ("local", "test"):
            return
        raise WebhookSigningSecretNotConfiguredException(
            "VietQR webhook authentication secret is not configured"
        )

    if clean_api_key and authorization:
        parts = authorization.strip().split(None, 1)
        if (
            len(parts) == 2
            and parts[0].lower() == "apikey"
            and _constant_time_equal(parts[1].strip(), clean_api_key)
        ):
            return

    if clean_secret and signature:
        expected = hmac.new(clean_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        provided = signature.strip()
        if provided.lower().startswith("sha256="):
            provided = provided.split("=", 1)[1].strip()
        if _constant_time_equal(provided.lower(), expected.lower()):
            return

    raise UnauthorizedException("Invalid VietQR webhook authentication credentials")


def parse_sepay_webhook(raw_body: bytes) -> SepayWebhookEvent:
    """Parse raw SePay JSON body into a normalized ``SepayWebhookEvent``."""
    try:
        payload: Any = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise InvalidWebhookPayloadException("Invalid VietQR webhook JSON payload") from exc

    if not isinstance(payload, dict):
        raise MalformedWebhookEventException("VietQR webhook payload must be a JSON object")

    transfer_type = str(payload.get("transferType") or "").strip().lower()
    raw_amount = payload.get("transferAmount")
    try:
        transfer_amount = (
            int(Decimal(str(raw_amount)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            if raw_amount is not None
            else 0
        )
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise MalformedWebhookEventException("Invalid transferAmount in VietQR webhook") from exc

    content = str(payload.get("content") or payload.get("description") or "").strip()
    raw_code = payload.get("code")
    code = str(raw_code).strip() if raw_code else None
    raw_ref = payload.get("referenceCode")
    reference_code = str(raw_ref).strip() if raw_ref else None
    raw_id = payload.get("id")
    sepay_id = str(raw_id).strip() if raw_id is not None else None
    raw_gateway = payload.get("gateway")
    gateway = str(raw_gateway).strip() if raw_gateway else None

    return SepayWebhookEvent(
        sepay_id=sepay_id,
        gateway=gateway,
        transfer_type=transfer_type,
        transfer_amount=transfer_amount,
        content=content,
        code=code,
        reference_code=reference_code,
        tx_code=extract_tx_code(content, code),
    )
