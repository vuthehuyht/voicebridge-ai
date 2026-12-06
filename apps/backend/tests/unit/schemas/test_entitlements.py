"""Unit tests for PlanEntitlements schema, seed catalog, and UpgradeRequiredException."""

from decimal import Decimal

from app.core.config import Settings
from app.core.exceptions import UpgradeRequiredException, ValidationException
from app.schemas.entitlements import (
    DEFAULT_CREDIT_PACKS_SEED,
    DEFAULT_PLANS_SEED,
    PLAN_TIER_ORDER,
    PlanEntitlements,
)


def test_default_plans_seed_matches_spec_and_validates() -> None:
    assert [p["code"] for p in DEFAULT_PLANS_SEED] == ["FREE", "PRO", "BUSINESS", "ENTERPRISE"]
    prices = {p["code"]: p["price_usd"] for p in DEFAULT_PLANS_SEED}
    assert prices == {
        "FREE": Decimal("0.00"),
        "PRO": Decimal("19.00"),
        "BUSINESS": Decimal("59.00"),
        "ENTERPRISE": Decimal("199.00"),
    }
    credits = {p["code"]: p["monthly_credits"] for p in DEFAULT_PLANS_SEED}
    assert credits == {
        "FREE": Decimal("0.00"),
        "PRO": Decimal("1800.00"),
        "BUSINESS": Decimal("6000.00"),
        "ENTERPRISE": Decimal("21000.00"),
    }
    for plan in DEFAULT_PLANS_SEED:
        parsed = PlanEntitlements.model_validate(plan["entitlements"])
        dumped = parsed.model_dump(by_alias=True)
        assert dumped["maxTargetLangs"] >= 1
        assert dumped["maxListeners"] >= 2

    free_ent = PlanEntitlements.model_validate(DEFAULT_PLANS_SEED[0]["entitlements"])
    assert free_ent.allowed_room_modes == ["1_ON_1"]
    assert free_ent.max_room_duration_minutes == 15
    assert free_ent.allow_tts is False

    ent_ent = PlanEntitlements.model_validate(DEFAULT_PLANS_SEED[3]["entitlements"])
    assert ent_ent.max_listeners == 1000
    assert ent_ent.branding_level == "WHITE_LABEL"
    assert ent_ent.max_room_duration_minutes is None
    assert PLAN_TIER_ORDER["FREE"] < PLAN_TIER_ORDER["PRO"] < PLAN_TIER_ORDER["ENTERPRISE"]


def test_default_credit_packs_seed_matches_spec() -> None:
    assert [p["code"] for p in DEFAULT_CREDIT_PACKS_SEED] == ["PACK_S", "PACK_M", "PACK_L"]
    assert [(p["price_usd"], p["base_credits"]) for p in DEFAULT_CREDIT_PACKS_SEED] == [
        (Decimal("10.00"), Decimal("1000.00")),
        (Decimal("30.00"), Decimal("3000.00")),
        (Decimal("100.00"), Decimal("10000.00")),
    ]


def test_upgrade_required_and_validation_error_codes() -> None:
    exc = UpgradeRequiredException(
        message="TTS requires PRO plan",
        feature="allowTts",
        required_plan="PRO",
        current_plan="FREE",
    )
    assert exc.status_code == 403
    assert exc.error_code == "UPGRADE_REQUIRED"
    assert isinstance(exc.details, dict)
    assert exc.details["requiredPlan"] == "PRO"
    assert exc.details["feature"] == "allowTts"

    val_exc = ValidationException("Disposable email", error_code="DISPOSABLE_EMAIL_BLOCKED")
    assert val_exc.status_code == 422
    assert val_exc.error_code == "DISPOSABLE_EMAIL_BLOCKED"


def test_settings_include_ses_anti_abuse_and_sweep_defaults() -> None:
    s = Settings(env="test")
    assert s.ses.sender_email
    assert s.anti_abuse.register_ip_max_attempts == 5
    assert s.anti_abuse.register_ip_window_seconds == 86400
    assert s.credit_sweep.interval_seconds == 3600


def test_custom_vocabulary_entitlements_are_removed() -> None:
    # The custom vocabulary feature was dropped: no plan advertises it any more, and rows or
    # Redis caches still holding the old keys must load without exposing them again.
    removed = {"maxCustomVocabs", "maxTermsPerVocab"}
    for plan in DEFAULT_PLANS_SEED:
        assert removed.isdisjoint(plan["entitlements"])

    legacy = {**DEFAULT_PLANS_SEED[1]["entitlements"], "maxCustomVocabs": 2, "maxTermsPerVocab": 50}
    dumped = PlanEntitlements.model_validate(legacy).model_dump(by_alias=True)
    assert removed.isdisjoint(dumped)
