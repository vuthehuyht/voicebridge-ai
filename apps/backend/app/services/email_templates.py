"""Jinja2 renderer for branded transactional emails (app/templates/email/*.html.j2).

Each template extends base.html.j2 and defines `subject`, `preheader`, `heading`, `body`
and `text` blocks, so copy and layout live in template files while this module only
chooses the template for an event and renders the three parts SES needs.
"""

from __future__ import annotations

import html
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, Template, select_autoescape

from app.utils.billing_display import BRAND_NAME, BRAND_PRIMARY_DARK_HEX, BRAND_PRIMARY_HEX

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "email"

FONT_STACK = (
    "'Be Vietnam Pro',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,"
    "sans-serif"
)
# Mirrors the web theme (Tailwind slate + indigo-600 primary).
COLORS: dict[str, str] = {
    "primary": BRAND_PRIMARY_HEX,
    "primary_dark": BRAND_PRIMARY_DARK_HEX,
    "slate_900": "#0F172A",
    "slate_600": "#475569",
    "slate_500": "#64748B",
    "slate_200": "#E2E8F0",
    "slate_100": "#F1F5F9",
    "slate_50": "#F8FAFC",
    "indigo_50": "#EEF2FF",
    "indigo_100": "#E0E7FF",
}
TONES: dict[str, dict[str, str]] = {
    "success": {"bg": "#ECFDF5", "fg": "#047857"},
    "warning": {"bg": "#FFFBEB", "fg": "#B45309"},
    "danger": {"bg": "#FEF2F2", "fg": "#B91C1C"},
    "info": {"bg": COLORS["indigo_50"], "fg": BRAND_PRIMARY_DARK_HEX},
}

# Keyed by NotificationEvent value (kept as str to avoid importing the service layer here).
EVENT_TEMPLATES: dict[str, str] = {
    "AUTH_OTP_OR_RESET": "auth_otp.html.j2",
    "VIETQR_RENEWAL_REMINDER": "vietqr_renewal_reminder.html.j2",
    "STRIPE_PAST_DUE": "stripe_past_due.html.j2",
    "AUTO_TOPUP_FAILED": "auto_topup_failed.html.j2",
    "PROMO_EXPIRING_SOON": "promo_expiring_soon.html.j2",
    "TRANSCRIPT_READY": "transcript_ready.html.j2",
    "AI_SUMMARY_READY": "ai_summary_ready.html.j2",
}
# PAYMENT_SUCCEEDED has one template per purchase type (plan upgrade vs. credit purchase).
PAYMENT_TEMPLATES: dict[str, str] = {
    "PLAN": "payment_plan.html.j2",
    "TOPUP": "payment_topup.html.j2",
    "AUTO_TOPUP": "payment_auto_topup.html.j2",
}
PAYMENT_FALLBACK_TEMPLATE = "payment_generic.html.j2"

# Every variable a template may reference; missing ones default to "" so templates can
# use simple truthiness checks while StrictUndefined still catches typos in templates.
TEMPLATE_VARIABLES = (
    "otpCode",
    "purchaseType",
    "itemName",
    "planName",
    "creditsGranted",
    "bonusCredits",
    "amountUsd",
    "balanceAfter",
    "periodEnd",
    "paidAt",
    "transactionId",
    "daysLeft",
    "graceDays",
    "packCode",
    "promoCredits",
    "expiresAt",
    "roomTitle",
)


@dataclass(frozen=True, slots=True)
class RenderedEmail:
    subject: str
    html_body: str
    text_body: str


@lru_cache(maxsize=1)
def get_environment() -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(enabled_extensions=("j2",), default=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
    )
    env.globals.update(
        brand_name=BRAND_NAME,
        font_stack=FONT_STACK,
        colors=COLORS,
        tones=TONES,
    )
    return env


def template_name_for(event: str, context: Mapping[str, str]) -> str:
    """Pick the template for an event; PAYMENT_SUCCEEDED varies by purchaseType."""
    if event == "PAYMENT_SUCCEEDED":
        purchase_type = context.get("purchaseType", "").upper()
        return PAYMENT_TEMPLATES.get(purchase_type, PAYMENT_FALLBACK_TEMPLATE)
    try:
        return EVENT_TEMPLATES[event]
    except KeyError as exc:
        raise ValueError(f"Unsupported notification event: {event}") from exc


def _app_links(app_url: str) -> dict[str, str]:
    base = app_url.rstrip("/")
    return {
        "billing_url": f"{base}/dashboard/billing" if base else "",
        "dashboard_url": f"{base}/dashboard" if base else "",
    }


def _render_block(template: Template, name: str, variables: dict[str, str]) -> str:
    # Running the root first executes the child's top-level {% set %} statements
    # (badge, rows, ...) so standalone blocks see the same variables as the page.
    context = template.new_context(variables)
    for _ in template.root_render_func(context):
        pass
    return "".join(template.blocks[name](context))


def render_email(event: str, context: Mapping[str, str], app_url: str = "") -> RenderedEmail:
    """Render subject, HTML body and plain-text body for one notification."""
    variables: dict[str, str] = dict.fromkeys(TEMPLATE_VARIABLES, "")
    variables.update({key: value for key, value in context.items() if key in TEMPLATE_VARIABLES})
    variables.update(_app_links(app_url))

    template = get_environment().get_template(template_name_for(event, variables))
    html_body = template.render(variables)
    # Subject/text come from autoescaped blocks; unescape back to plain text and collapse
    # whitespace (subject must be a single header line).
    subject = " ".join(html.unescape(_render_block(template, "subject", variables)).split())
    text_body = _render_block(template, "text", variables).strip() + f"\n\n— {BRAND_NAME}\n"
    return RenderedEmail(subject=subject, html_body=html_body, text_body=text_body)
