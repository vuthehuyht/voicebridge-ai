"""Unit tests for ADM-03 request and response schemas."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.entitlements import PlanEntitlements
from app.schemas.requests.admin_pricing import (
    AdminUpdateCreditPackRequest,
    AdminUpdatePlanRequest,
    AdminUpdatePricingConfigRequest,
)
from app.schemas.responses.admin_pricing import AdminPricingConfigItem


def test_admin_update_plan_and_pack_schemas() -> None:
    ent = PlanEntitlements(maxListeners=250, allowTts=True)
    req = AdminUpdatePlanRequest(
        name="Pro Plus",
        priceUsd=Decimal("29.00"),
        monthlyCredits=Decimal("2000.00"),
        topupBonusPct=10,
        isActive=True,
        entitlements=ent,
        reason="Q4 pricing update",
    )
    assert req.price_usd == Decimal("29.00")
    assert req.entitlements.max_listeners == 250

    with pytest.raises(ValidationError):
        AdminUpdatePlanRequest(
            name="Pro",
            priceUsd=Decimal("-1.00"),
            monthlyCredits=Decimal("100"),
            topupBonusPct=0,
            isActive=True,
            entitlements=ent,
            reason="Negative price",
        )

    with pytest.raises(ValidationError):
        AdminUpdateCreditPackRequest(
            name="Pack S",
            priceUsd=Decimal("0"),
            baseCredits=Decimal("500"),
            isActive=True,
            reason="Zero price",
        )

    with pytest.raises(ValidationError):
        AdminUpdatePlanRequest(
            name="   ",
            priceUsd=Decimal("10.00"),
            monthlyCredits=Decimal("100"),
            topupBonusPct=0,
            isActive=True,
            entitlements=ent,
            reason="Whitespace-only plan name",
        )

    with pytest.raises(ValidationError):
        AdminUpdateCreditPackRequest(
            name="   ",
            priceUsd=Decimal("10.00"),
            baseCredits=Decimal("500"),
            isActive=True,
            reason="Whitespace-only pack name",
        )

    trimmed_req = AdminUpdatePlanRequest(
        name="  Pro Plus  ",
        priceUsd=Decimal("29.00"),
        monthlyCredits=Decimal("2000.00"),
        topupBonusPct=10,
        isActive=True,
        entitlements=ent,
        reason="Trimmed name check",
    )
    assert trimmed_req.name == "Pro Plus"


def test_admin_update_pricing_config_schema() -> None:
    req = AdminUpdatePricingConfigRequest(
        sttCreditsPerMin=Decimal("6.0000"),
        mtCreditsPer1kChars=Decimal("3.5000"),
        ttsCreditsPer1kChars=Decimal("4.2000"),
        listenerCreditsPer100Min=Decimal("0.5000"),
        aiSummaryProCredits=Decimal("15.00"),
        aiSummaryBusinessCredits=Decimal("25.00"),
        sttCogsUsdPerMin=Decimal("0.024000"),
        mtCogsUsdPer1kChars=Decimal("0.015000"),
        ttsCogsUsdPer1kChars=Decimal("0.016000"),
        fanoutCogsUsdPer100Min=Decimal("0.002000"),
        usdToVndRate=25800,
        reason="FX adjustment",
    )
    assert req.usd_to_vnd_rate == 25800
    assert req.base_credits_per_min is None
    assert req.extra_lang_credits_per_min is None

    req_with_rates = AdminUpdatePricingConfigRequest(
        baseCreditsPerMin=Decimal("6.00"),
        extraLangCreditsPerMin=Decimal("2.50"),
        sttCreditsPerMin=Decimal("6.0000"),
        mtCreditsPer1kChars=Decimal("3.5000"),
        ttsCreditsPer1kChars=Decimal("4.2000"),
        listenerCreditsPer100Min=Decimal("0.5000"),
        aiSummaryProCredits=Decimal("15.00"),
        aiSummaryBusinessCredits=Decimal("25.00"),
        sttCogsUsdPerMin=Decimal("0.024000"),
        mtCogsUsdPer1kChars=Decimal("0.015000"),
        ttsCogsUsdPer1kChars=Decimal("0.016000"),
        fanoutCogsUsdPer100Min=Decimal("0.002000"),
        usdToVndRate=25800,
        reason="Room rate update",
    )
    assert req_with_rates.base_credits_per_min == Decimal("6.00")
    assert req_with_rates.extra_lang_credits_per_min == Decimal("2.50")

    from datetime import UTC, datetime

    item = AdminPricingConfigItem(
        id="cfg-1",
        version=1,
        is_active=True,
        base_credits_per_min=6.0,
        extra_lang_credits_per_min=2.5,
        stt_credits_per_min=6.0,
        mt_credits_per_1k_chars=3.5,
        tts_credits_per_1k_chars=4.2,
        listener_credits_per_100_min=0.5,
        ai_summary_pro_credits=15.0,
        ai_summary_business_credits=25.0,
        stt_cogs_usd_per_min=0.024,
        mt_cogs_usd_per_1k_chars=0.015,
        tts_cogs_usd_per_1k_chars=0.016,
        fanout_cogs_usd_per_100_min=0.002,
        usd_to_vnd_rate=25800,
        effective_from=datetime.now(UTC),
        created_by="adm-1",
        reason="Room rate update",
        created_at=datetime.now(UTC),
    )
    dumped = item.model_dump(by_alias=True)
    assert dumped["baseCreditsPerMin"] == 6.0
    assert dumped["extraLangCreditsPerMin"] == 2.5

    with pytest.raises(ValidationError):
        AdminUpdatePricingConfigRequest(
            baseCreditsPerMin=Decimal("0"),
            extraLangCreditsPerMin=Decimal("-1"),
            sttCreditsPerMin=Decimal("5.5"),
            mtCreditsPer1kChars=Decimal("3.5"),
            ttsCreditsPer1kChars=Decimal("4.0"),
            listenerCreditsPer100Min=Decimal("0.5"),
            aiSummaryProCredits=Decimal("15"),
            aiSummaryBusinessCredits=Decimal("25"),
            sttCogsUsdPerMin=Decimal("0.024"),
            mtCogsUsdPer1kChars=Decimal("0.015"),
            ttsCogsUsdPer1kChars=Decimal("0.016"),
            fanoutCogsUsdPer100Min=Decimal("0.002"),
            usdToVndRate=25500,
            reason="Invalid room rate",
        )

    with pytest.raises(ValidationError):
        AdminUpdatePricingConfigRequest(
            sttCreditsPerMin=Decimal("5.5"),
            mtCreditsPer1kChars=Decimal("3.5"),
            ttsCreditsPer1kChars=Decimal("4.0"),
            listenerCreditsPer100Min=Decimal("0.5"),
            aiSummaryProCredits=Decimal("15"),
            aiSummaryBusinessCredits=Decimal("25"),
            sttCogsUsdPerMin=Decimal("0.024"),
            mtCogsUsdPer1kChars=Decimal("0.015"),
            ttsCogsUsdPer1kChars=Decimal("0.016"),
            fanoutCogsUsdPer100Min=Decimal("0.002"),
            usdToVndRate=500,
            reason="Too low FX rate",
        )
