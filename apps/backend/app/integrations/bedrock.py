"""Bedrock Integration: Amazon Bedrock Converse API for On-Demand AI Meeting Summary.

Uses forced tool use (`record_summary`) to obtain structured JSON output from the model,
with an automatic deterministic mock for local development and pytest runs.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import aioboto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_BEDROCK_BOTO_CONFIG = Config(connect_timeout=3, read_timeout=30, max_pool_connections=20)
_TOOL_NAME = "record_summary"
# Accept `mm:ss` (2-digit minutes 00-59) or `h:mm:ss` / `hh:mm:ss` (00-59 minutes/seconds).
_CLOCK_TIMESTAMP_RE = re.compile(r"^(?:[0-5]\d:[0-5]\d|\d{1,2}:[0-5]\d:[0-5]\d)$")
_PROMPT_LINE_TS_RE = re.compile(r"^\[([0-5]\d:[0-5]\d|\d{1,2}:[0-5]\d:[0-5]\d)\]")

_RECORD_SUMMARY_TOOL_SPEC: dict[str, Any] = {
    "toolSpec": {
        "name": _TOOL_NAME,
        "description": "Record the structured meeting summary extracted from the transcript.",
        "inputSchema": {
            "json": {
                "type": "object",
                "properties": {
                    "overview": {
                        "type": "string",
                        "description": (
                            "Concise paragraph summarizing the meeting in the requested language."
                        ),
                    },
                    "keyTakeaways": {
                        "type": "array",
                        "maxItems": 10,
                        "items": {
                            "type": "object",
                            "properties": {
                                "timestamp": {
                                    "type": "string",
                                    "description": (
                                        "Exact mm:ss or h:mm:ss clock from a transcript line."
                                    ),
                                },
                                "topic": {"type": "string"},
                                "summary": {"type": "string"},
                            },
                            "required": ["timestamp", "topic", "summary"],
                        },
                    },
                    "actionItems": {
                        "type": "array",
                        "maxItems": 10,
                        "items": {"type": "string"},
                    },
                },
                "required": ["overview", "keyTakeaways", "actionItems"],
            }
        },
    }
}


class SummaryModelError(Exception):
    """Raised when Bedrock fails or returns malformed/unusable summary output."""


@dataclass(frozen=True, slots=True)
class SummaryTakeaway:
    """Single key takeaway anchored to a transcript clock timestamp."""

    timestamp: str
    topic: str
    summary: str


@dataclass(frozen=True, slots=True)
class GeneratedSummary:
    """Structured meeting summary and token usage returned by the model."""

    overview: str
    key_takeaways: list[SummaryTakeaway]
    action_items: list[str]
    model_id: str
    input_tokens: int
    output_tokens: int


def _extract_tool_input(response: dict[str, Any]) -> dict[str, Any]:
    """Extract the `record_summary` toolUse input dict or raise SummaryModelError."""
    content = response.get("output", {}).get("message", {}).get("content")
    if not isinstance(content, list):
        raise SummaryModelError("Bedrock response missing message content list")
    for block in content:
        if not isinstance(block, dict):
            continue
        tool_use = block.get("toolUse")
        if isinstance(tool_use, dict) and tool_use.get("name") == _TOOL_NAME:
            payload = tool_use.get("input")
            if isinstance(payload, dict):
                return payload
    raise SummaryModelError("Bedrock response did not invoke record_summary tool")


def _parse_takeaways(raw_items: Any) -> list[SummaryTakeaway]:
    if not isinstance(raw_items, list):
        return []
    takeaways: list[SummaryTakeaway] = []
    for item in raw_items[:10]:
        if not isinstance(item, dict):
            continue
        ts = str(item.get("timestamp") or "").strip()
        if not _CLOCK_TIMESTAMP_RE.match(ts):
            continue
        topic = str(item.get("topic") or "").strip()
        summary = str(item.get("summary") or "").strip()
        if not topic or not summary:
            continue
        takeaways.append(SummaryTakeaway(timestamp=ts, topic=topic, summary=summary))
    return takeaways


def _parse_action_items(raw_items: Any) -> list[str]:
    if not isinstance(raw_items, list):
        return []
    return [str(item).strip() for item in raw_items[:10] if str(item).strip()]


class SummaryModelClient(ABC):
    """Interface for asynchronous AI meeting summary generation."""

    @abstractmethod
    async def summarize(
        self, *, transcript: str, language: str, title: str
    ) -> GeneratedSummary: ...

    async def startup(self) -> None:
        """Warm up persistent HTTP/TLS client resources."""
        return None

    async def aclose(self) -> None:
        """Release persistent HTTP/TLS client resources."""
        return None


class AwsBedrockClient(SummaryModelClient):
    """Amazon Bedrock Converse client powered by `aioboto3`."""

    def __init__(
        self,
        region: str,
        *,
        model_id: str,
        max_output_tokens: int = 2048,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
    ) -> None:
        self._region = region
        self._model_id = model_id
        self._max_output_tokens = max_output_tokens
        session_kwargs: dict[str, Any] = {}
        if aws_access_key_id and aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = aws_access_key_id
            session_kwargs["aws_secret_access_key"] = aws_secret_access_key
        self._session = aioboto3.Session(**session_kwargs)
        self._client_lock = asyncio.Lock()
        self._exit_stack: contextlib.AsyncExitStack | None = None
        self._client: Any | None = None

    async def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        async with self._client_lock:
            if self._client is not None:
                return self._client
            stack = contextlib.AsyncExitStack()
            try:
                client = await stack.enter_async_context(
                    self._session.client(
                        "bedrock-runtime",
                        region_name=self._region,
                        config=_BEDROCK_BOTO_CONFIG,
                    )
                )
            except BaseException:
                await stack.aclose()
                raise
            self._exit_stack = stack
            self._client = client
            return client

    async def startup(self) -> None:
        """Open the long-lived Amazon Bedrock Runtime client and connection pool."""
        await self._ensure_client()

    async def aclose(self) -> None:
        """Close the long-lived Amazon Bedrock Runtime client and connection pool."""
        async with self._client_lock:
            stack = self._exit_stack
            self._exit_stack = None
            self._client = None
        if stack is not None:
            await stack.aclose()

    async def summarize(self, *, transcript: str, language: str, title: str) -> GeneratedSummary:
        system_prompt = (
            f"Summarize this meeting transcript in {language}. "
            "Call the record_summary tool with a concise overview, up to 10 key takeaways, "
            "and up to 10 concrete action items. Every takeaway timestamp must be copied "
            "verbatim from a transcript line's [mm:ss] or [h:mm:ss] prefix."
        )
        client = await self._ensure_client()
        try:
            response = await client.converse(
                modelId=self._model_id,
                system=[{"text": system_prompt}],
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": f"Title: {title}\n\n{transcript}"}],
                    }
                ],
                inferenceConfig={
                    "maxTokens": self._max_output_tokens,
                    "temperature": 0.2,
                },
                toolConfig={
                    "tools": [_RECORD_SUMMARY_TOOL_SPEC],
                    "toolChoice": {"tool": {"name": _TOOL_NAME}},
                },
            )
        except (ClientError, BotoCoreError) as exc:
            raise SummaryModelError(f"Bedrock converse failed: {exc}") from exc

        payload = _extract_tool_input(response)
        overview = str(payload.get("overview") or "").strip()
        if not overview:
            raise SummaryModelError("Bedrock summary overview is missing or empty")

        usage = response.get("usage") or {}
        return GeneratedSummary(
            overview=overview,
            key_takeaways=_parse_takeaways(payload.get("keyTakeaways")),
            action_items=_parse_action_items(payload.get("actionItems")),
            model_id=self._model_id,
            input_tokens=int(usage.get("inputTokens") or 0),
            output_tokens=int(usage.get("outputTokens") or 0),
        )


class MockBedrockClient(SummaryModelClient):
    """Deterministic offline mock for local development and pytest suites."""

    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.calls: list[dict[str, str]] = []
        self.fail_with = fail_with

    async def summarize(self, *, transcript: str, language: str, title: str) -> GeneratedSummary:
        self.calls.append({"transcript": transcript, "language": language, "title": title})
        if self.fail_with is not None:
            raise self.fail_with

        first_ts = "00:00"
        for line in transcript.splitlines():
            match = _PROMPT_LINE_TS_RE.match(line.strip())
            if match:
                first_ts = match.group(1)
                break

        return GeneratedSummary(
            overview=f"Summary for {title} ({language}).",
            key_takeaways=[
                SummaryTakeaway(
                    timestamp=first_ts,
                    topic="Key discussion",
                    summary=f"Main points from {title}.",
                )
            ],
            action_items=[f"Review {title} follow-ups"],
            model_id="mock-bedrock",
            input_tokens=max(1, len(transcript) // 4),
            output_tokens=120,
        )


_bedrock_instance: SummaryModelClient | None = None


def get_bedrock_client() -> SummaryModelClient:
    """Retrieve singleton SummaryModelClient (Mock in local/test, AWS in deployed envs)."""
    global _bedrock_instance
    if _bedrock_instance is None:
        settings = get_settings()
        if settings.env in {"local", "test"}:
            _bedrock_instance = MockBedrockClient()
        else:
            _bedrock_instance = AwsBedrockClient(
                region=settings.ai.bedrock_region or settings.aws_region,
                model_id=settings.ai.bedrock_model_id,
                max_output_tokens=settings.ai.bedrock_max_output_tokens,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
            )
    return _bedrock_instance


def set_bedrock_client(client: SummaryModelClient | None) -> None:
    """Explicitly override or reset SummaryModelClient for test dependency injection."""
    global _bedrock_instance
    _bedrock_instance = client


async def init_bedrock_client() -> None:
    """Warm up singleton SummaryModelClient during FastAPI startup."""
    await get_bedrock_client().startup()


async def close_bedrock_client() -> None:
    """Close singleton SummaryModelClient during FastAPI shutdown."""
    global _bedrock_instance
    client = _bedrock_instance
    _bedrock_instance = None
    if client is not None:
        await client.aclose()
