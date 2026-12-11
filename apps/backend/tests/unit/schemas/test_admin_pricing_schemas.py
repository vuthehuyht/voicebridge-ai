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
