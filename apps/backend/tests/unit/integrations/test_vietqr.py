"""Unit tests for VietQR EMVCo payload builder, PNG renderer, and SePay webhook parser."""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest

from app.core.exceptions import (
    InvalidWebhookPayloadException,
    MalformedWebhookEventException,
    UnauthorizedException,
    WebhookSigningSecretNotConfiguredException,
)
from app.integrations.vietqr import (
    build_vietqr_payload,
    crc16_ccitt_false,
    extract_tx_code,
    parse_sepay_webhook,
    render_vietqr_data_url,
    verify_sepay_webhook_auth,
)


def test_build_vietqr_payload_includes_tpbank_bin_amount_tx_and_valid_crc() -> None:
    payload = build_vietqr_payload(
        bank_bin="970423",
        account_number="0000000001",
        amount_vnd=484500,
        tx_code="TR123456",
    )
    assert payload.startswith("000201010212")
    assert "A000000727" in payload
    assert "970423" in payload
    assert "0000000001" in payload
    assert "5303704" in payload
    assert "5406484500" in payload
    assert "TR123456" in payload
    # Last 4 chars are CRC-16/CCITT-FALSE over everything before them
    body, checksum = payload[:-4], payload[-4:]
    assert crc16_ccitt_false(body) == checksum


async def test_render_vietqr_data_url_returns_png_base64() -> None:
    payload = build_vietqr_payload(
        bank_bin="970423",
        account_number="0000000001",
        amount_vnd=255000,
        tx_code="TR654321",
    )
    data_url = await render_vietqr_data_url(payload)
    assert data_url.startswith("data:image/png;base64,")
    assert len(data_url) > 100


def test_extract_tx_code_supports_code_field_and_embedded_content() -> None:
    assert extract_tx_code("Chuyen khoan tr998877", None) == "TR998877"
    assert extract_tx_code("Thanh toan", "TR112233") == "TR112233"
    assert extract_tx_code("Khong co ma", None) is None
    # Glued to other text still matches, but a 7+ digit run never yields a shorter code.
    assert extract_tx_code("CKTR123456 thanh toan", None) == "TR123456"
    assert extract_tx_code("REF TR1234567", None) is None


def test_verify_sepay_webhook_auth_rejects_non_ascii_credentials_with_401() -> None:
    with pytest.raises(UnauthorizedException):
        verify_sepay_webhook_auth(
            raw_body=b"{}",
            authorization="Apikey kh\u00f3a",
            signature="ch\u1eef k\u00fd",
            api_key="sepay-key",
            webhook_secret="secret",
            env="production",
        )


def test_verify_sepay_webhook_auth_apikey_hmac_and_fail_closed() -> None:
    body = b'{"id": 1, "transferType": "in", "transferAmount": 50000}'
    # Local/test allows unconfigured secret
    verify_sepay_webhook_auth(
        raw_body=body,
        authorization=None,
        signature=None,
        api_key=None,
        webhook_secret=None,
        env="test",
    )

    # Non-local fails closed if unconfigured
    with pytest.raises(WebhookSigningSecretNotConfiguredException):
        verify_sepay_webhook_auth(
            raw_body=body,
            authorization=None,
            signature=None,
            api_key=None,
            webhook_secret=None,
            env="production",
        )

    # Apikey auth
    verify_sepay_webhook_auth(
        raw_body=body,
        authorization="Apikey secret-key-1",
        signature=None,
        api_key="secret-key-1",
        webhook_secret=None,
        env="production",
    )
    with pytest.raises(UnauthorizedException):
        verify_sepay_webhook_auth(
            raw_body=body,
            authorization="Apikey wrong-key",
            signature=None,
            api_key="secret-key-1",
            webhook_secret=None,
            env="production",
        )

    # HMAC-SHA256 signature auth
    sig = hmac.new(b"hmac-secret", body, hashlib.sha256).hexdigest()
    verify_sepay_webhook_auth(
        raw_body=body,
        authorization=None,
        signature=f"sha256={sig}",
        api_key=None,
        webhook_secret="hmac-secret",
        env="production",
    )


def test_parse_sepay_webhook_validates_json_and_extracts_fields() -> None:
    raw = json.dumps(
        {
            "id": 92704,
            "gateway": "TPBank",
            "transferType": "in",
            "transferAmount": 484500,
            "content": "Thanh toan TR482910",
            "referenceCode": "FT26012345",
        }
    ).encode("utf-8")
    event = parse_sepay_webhook(raw)
    assert event.sepay_id == "92704"
    assert event.gateway == "TPBank"
    assert event.transfer_type == "in"
    assert event.transfer_amount == 484500
    assert event.tx_code == "TR482910"
    assert event.reference_code == "FT26012345"

    with pytest.raises(InvalidWebhookPayloadException):
        parse_sepay_webhook(b"not-json")

    with pytest.raises(MalformedWebhookEventException):
        parse_sepay_webhook(b"[1, 2, 3]")
