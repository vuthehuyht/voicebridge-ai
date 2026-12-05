"""Unit tests for the Jinja2 transactional email renderer (app.services.email_templates)."""

from __future__ import annotations

import pytest

from app.services.email_templates import (
    EVENT_TEMPLATES,
    PAYMENT_FALLBACK_TEMPLATE,
    PAYMENT_TEMPLATES,
    get_environment,
    render_email,
    template_name_for,
)

APP_URL = "https://app.example.com/"

PLAN_CONTEXT = {
    "purchaseType": "PLAN",
    "itemName": "Pro plan",
    "planName": "Pro",
    "creditsGranted": "1.800 Cr",
    "amountUsd": "$19.00",
    "balanceAfter": "3.000 Cr",
    "periodEnd": "29/12/2026 13:13 (GMT+7)",
    "paidAt": "29/11/2026 13:13 (GMT+7)",
    "transactionId": "sub_chk_123",
}
TOPUP_CONTEXT = {
    "purchaseType": "TOPUP",
    "itemName": "Credit pack Starter (PACK_S)",
    "creditsGranted": "1.100 Cr",
    "bonusCredits": "+100 Cr",
    "amountUsd": "$10.00",
    "transactionId": "topup_chk_123",
}


def test_every_template_compiles() -> None:
    env = get_environment()
    names = {*EVENT_TEMPLATES.values(), *PAYMENT_TEMPLATES.values(), PAYMENT_FALLBACK_TEMPLATE}
    for name in names:
        env.get_template(name)


@pytest.mark.parametrize("event", sorted(EVENT_TEMPLATES))
def test_non_payment_events_render_with_empty_context(event: str) -> None:
    rendered = render_email(event, {}, APP_URL)
    assert rendered.subject
    assert "\n" not in rendered.subject
    assert rendered.html_body.startswith("<!DOCTYPE html>")
    assert '<html lang="en">' in rendered.html_body
    assert "VoiceBridge AI" in rendered.html_body
    assert rendered.text_body.strip().endswith("VoiceBridge AI")


def test_payment_template_selection_by_purchase_type() -> None:
    assert template_name_for("PAYMENT_SUCCEEDED", {"purchaseType": "plan"}) == (
        "payment_plan.html.j2"
    )
    assert template_name_for("PAYMENT_SUCCEEDED", {"purchaseType": "TOPUP"}) == (
        "payment_topup.html.j2"
    )
    assert template_name_for("PAYMENT_SUCCEEDED", {"purchaseType": "AUTO_TOPUP"}) == (
        "payment_auto_topup.html.j2"
    )
    assert template_name_for("PAYMENT_SUCCEEDED", {}) == PAYMENT_FALLBACK_TEMPLATE
    with pytest.raises(ValueError, match="Unsupported notification event"):
        template_name_for("UNKNOWN_EVENT", {})


def test_plan_upgrade_email_content() -> None:
    rendered = render_email("PAYMENT_SUCCEEDED", PLAN_CONTEXT, APP_URL)
    assert rendered.subject == "Upgrade successful: Pro plan is now active"
    assert "Welcome to the Pro plan!" in rendered.html_body
    assert "+1.800 Cr" in rendered.html_body
    assert "Valid until" in rendered.html_body
    assert 'href="https://app.example.com/dashboard/billing"' in rendered.html_body
    assert "- Transaction ID: sub_chk_123" in rendered.text_body
    assert "https://app.example.com/dashboard/billing" in rendered.text_body


def test_topup_email_content_and_hidden_empty_rows() -> None:
    rendered = render_email("PAYMENT_SUCCEEDED", TOPUP_CONTEXT, APP_URL)
    assert rendered.subject == "1.100 Cr added to your wallet"
    assert "Credit purchase successful" in rendered.html_body
    assert "Bonus credits" in rendered.html_body
    # Rows without a value (balanceAfter, paidAt) are omitted from the details table.
    assert "Current wallet balance" not in rendered.html_body
    assert "Date" not in rendered.text_body


def test_auto_topup_email_variant() -> None:
    rendered = render_email(
        "PAYMENT_SUCCEEDED", {**TOPUP_CONTEXT, "purchaseType": "AUTO_TOPUP"}, APP_URL
    )
    assert rendered.subject == "Auto top-up successful: +1.100 Cr"
    assert "Manage Auto Top-up" in rendered.html_body


def test_generic_payment_email_without_purchase_type() -> None:
    rendered = render_email("PAYMENT_SUCCEEDED", {"itemName": "Plan X"}, APP_URL)
    assert rendered.subject == "Payment successful: Plan X"


def test_values_are_escaped_in_html_but_plain_in_subject_and_text() -> None:
    rendered = render_email(
        "TRANSCRIPT_READY", {"roomTitle": 'Q&A <script>alert("x")</script>'}, APP_URL
    )
    assert "<script>" not in rendered.html_body
    assert "Q&amp;A &lt;script&gt;" in rendered.html_body
    assert rendered.subject == 'Transcript is ready: Q&A <script>alert("x")</script>'
    assert "Q&A <script>" in rendered.text_body


def test_unknown_context_keys_are_ignored_and_links_empty_without_app_url() -> None:
    rendered = render_email("AI_SUMMARY_READY", {"roomTitle": "Demo", "evil": "{{ 7*7 }}"})
    assert "49" not in rendered.html_body
    assert "href=" not in rendered.html_body  # no CTA when the app URL is unknown
