"""Unit tests for AI summary response schemas (app.schemas.responses.summary)."""

from datetime import UTC, datetime
from decimal import Decimal

from app.schemas.responses.summary import (
    AiSummaryResponse,
    LanguageSummaryResponse,
    SummaryTakeawayResponse,
)


def test_ai_summary_response_alias_validation_and_serialization() -> None:
    payload = {
        "roomId": "rm_1",
        "generatedAt": datetime(2026, 12, 8, 10, 0, tzinfo=UTC),
        "modelId": "global.anthropic.claude-haiku-4-5-20251001-v1:0",
        "creditsCharged": "15.00",
        "summariesByLang": {
            "vi-VN": {
                "overview": "Tong quan.",
                "keyTakeaways": [
                    {"timestamp": "01:05", "topic": "Vi Credit", "summary": "Tru 3 ngan."}
                ],
                "actionItems": ["Deploy"],
            }
        },
    }
    parsed = AiSummaryResponse.model_validate(payload)
    assert parsed.cached is False
    assert parsed.credits_charged == Decimal("15.00")
    assert isinstance(parsed.summaries_by_lang["vi-VN"], LanguageSummaryResponse)
    assert isinstance(parsed.summaries_by_lang["vi-VN"].key_takeaways[0], SummaryTakeawayResponse)

    dumped = parsed.model_dump(by_alias=True, mode="json")
    assert dumped["roomId"] == "rm_1"
    assert dumped["creditsCharged"] == "15.00"
    assert dumped["summariesByLang"]["vi-VN"]["keyTakeaways"][0]["timestamp"] == "01:05"
    assert dumped["summariesByLang"]["vi-VN"]["actionItems"] == ["Deploy"]
    assert dumped["cached"] is False
