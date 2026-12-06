"""Unit tests for Amazon Bedrock summary client (app.integrations.bedrock)."""

from __future__ import annotations

from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.core.config import get_settings


class _StubBotoBedrock:
    def __init__(
        self, response: dict[str, Any] | None = None, error: Exception | None = None
    ) -> None:
        self.response = response or {}
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def converse(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


async def test_mock_bedrock_returns_deterministic_summary() -> None:
    from app.integrations.bedrock import MockBedrockClient

    client = MockBedrockClient()
    result = await client.summarize(
        transcript="[00:05] Hello everyone",
        language="en-US",
        title="Weekly Sync",
    )
    assert result.overview
    assert len(result.key_takeaways) >= 1
    assert result.key_takeaways[0].timestamp == "00:05"
    assert result.model_id == "mock-bedrock"
    assert len(client.calls) == 1


async def test_aws_bedrock_parses_tool_use() -> None:
    from app.integrations.bedrock import AwsBedrockClient

    settings = get_settings()
    stub = _StubBotoBedrock(
        response={
            "output": {
                "message": {
                    "content": [
                        {
                            "toolUse": {
                                "name": "record_summary",
                                "input": {
                                    "overview": "Session covered billing architecture.",
                                    "keyTakeaways": [
                                        {
                                            "timestamp": "02:15",
                                            "topic": "Credit Wallet",
                                            "summary": "Deducts promo then plan then topup.",
                                        }
                                    ],
                                    "actionItems": ["Ship EP08-S3"],
                                },
                            }
                        }
                    ]
                }
            },
            "usage": {"inputTokens": 1200, "outputTokens": 300},
        }
    )
    client = AwsBedrockClient(
        region="ap-southeast-1",
        model_id=settings.ai.bedrock_model_id,
        max_output_tokens=settings.ai.bedrock_max_output_tokens,
    )
    client._client = stub

    result = await client.summarize(
        transcript="[02:15] Credit wallet discussion",
        language="en-US",
        title="Architecture Review",
    )

    assert result.overview == "Session covered billing architecture."
    assert len(result.key_takeaways) == 1
    assert result.key_takeaways[0].timestamp == "02:15"
    assert result.key_takeaways[0].topic == "Credit Wallet"
    assert result.action_items == ["Ship EP08-S3"]
    assert result.input_tokens == 1200
    assert result.output_tokens == 300
    assert len(stub.calls) == 1
    req = stub.calls[0]
    assert req["modelId"] == settings.ai.bedrock_model_id
    assert req["toolConfig"]["toolChoice"] == {"tool": {"name": "record_summary"}}


async def test_aws_bedrock_drops_invalid_timestamps() -> None:
    from app.integrations.bedrock import AwsBedrockClient

    stub = _StubBotoBedrock(
        response={
            "output": {
                "message": {
                    "content": [
                        {
                            "toolUse": {
                                "name": "record_summary",
                                "input": {
                                    "overview": "Overview text.",
                                    "keyTakeaways": [
                                        {"timestamp": "2:15", "topic": "Bad1", "summary": "s1"},
                                        {"timestamp": "02:15", "topic": "Good1", "summary": "s2"},
                                        {"timestamp": "1:05:09", "topic": "Good2", "summary": "s3"},
                                        {"timestamp": "00:75", "topic": "BadSec", "summary": "s4"},
                                        {"timestamp": "99:99", "topic": "BadMin", "summary": "s5"},
                                        {"timestamp": "soon", "topic": "Bad2", "summary": "s6"},
                                    ],
                                    "actionItems": [],
                                },
                            }
                        }
                    ]
                }
            },
            "usage": {"inputTokens": 100, "outputTokens": 50},
        }
    )
    client = AwsBedrockClient(region="ap-southeast-1", model_id="m1")
    client._client = stub

    result = await client.summarize(transcript="[02:15] A", language="en-US", title="T")
    assert [t.timestamp for t in result.key_takeaways] == ["02:15", "1:05:09"]


async def test_aws_bedrock_raises_on_missing_tool_use() -> None:
    from app.integrations.bedrock import AwsBedrockClient, SummaryModelError

    client = AwsBedrockClient(region="ap-southeast-1", model_id="m1")
    client._client = _StubBotoBedrock(
        response={"output": {"message": {"content": [{"text": "Plain text only"}]}}}
    )
    with pytest.raises(SummaryModelError):
        await client.summarize(transcript="[00:01] A", language="en-US", title="T")

    client._client = _StubBotoBedrock(
        response={
            "output": {
                "message": {
                    "content": [
                        {
                            "toolUse": {
                                "name": "record_summary",
                                "input": {"overview": "   ", "keyTakeaways": [], "actionItems": []},
                            }
                        }
                    ]
                }
            }
        }
    )
    with pytest.raises(SummaryModelError):
        await client.summarize(transcript="[00:01] A", language="en-US", title="T")


async def test_aws_bedrock_wraps_client_errors() -> None:
    from app.integrations.bedrock import AwsBedrockClient, SummaryModelError

    client = AwsBedrockClient(region="ap-southeast-1", model_id="m1")
    client._client = _StubBotoBedrock(
        error=ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "Denied"}},
            "Converse",
        )
    )
    with pytest.raises(SummaryModelError):
        await client.summarize(transcript="[00:01] A", language="en-US", title="T")


def test_get_bedrock_client_uses_mock_in_test_env() -> None:
    from app.integrations.bedrock import (
        MockBedrockClient,
        get_bedrock_client,
        set_bedrock_client,
    )

    set_bedrock_client(None)
    try:
        client = get_bedrock_client()
        assert isinstance(client, MockBedrockClient)
    finally:
        set_bedrock_client(None)
