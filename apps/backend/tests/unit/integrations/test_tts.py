"""Unit tests for multi-provider TTS integration (Amazon Polly + Azure AI Speech)."""

from __future__ import annotations

from typing import Any

import pytest

from app.integrations.tts import (
    AzureSpeechTTSClient,
    MockTTSClient,
    MultiProviderTTSClient,
    PollyTTSClient,
    get_tts_client,
    set_tts_client,
)


@pytest.mark.asyncio
async def test_mock_tts_client_records_calls_and_supports_failure_injection() -> None:
    client = MockTTSClient(raise_for_langs={"ja-JP"})
    audio = await client.synthesize(text="Xin chao", lang="en-US")
    assert audio is not None and len(audio) > 0
    assert client.calls == [{"text": "Xin chao", "lang": "en-US"}]

    with pytest.raises(RuntimeError, match="ja-JP"):
        await client.synthesize(text="Xin chao", lang="ja-JP")


@pytest.mark.asyncio
async def test_multi_provider_client_routes_vi_th_id_to_azure_and_rest_to_polly() -> None:
    class _FakePolly:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        async def synthesize(self, *, text: str, lang: str) -> bytes | None:
            self.calls.append((text, lang))
            return b"polly-audio"

    class _FakeAzure:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        async def synthesize(self, *, text: str, lang: str) -> bytes | None:
            self.calls.append((text, lang))
            return b"azure-audio"

    polly = _FakePolly()
    azure = _FakeAzure()
    router = MultiProviderTTSClient(polly_client=polly, azure_client=azure)  # type: ignore[arg-type]

    assert await router.synthesize(text="hello", lang="en-US") == b"polly-audio"
    assert await router.synthesize(text="xin chao", lang="vi-VN") == b"azure-audio"
    assert await router.synthesize(text="sawasdee", lang="th-TH") == b"azure-audio"
    assert polly.calls == [("hello", "en-US")]
    assert azure.calls == [("xin chao", "vi-VN"), ("sawasdee", "th-TH")]


@pytest.mark.asyncio
async def test_azure_speech_client_returns_none_on_http_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    class _FailingAsyncClient:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            pass

        async def __aenter__(self) -> "_FailingAsyncClient":
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def post(self, *_a: Any, **_k: Any) -> httpx.Response:
            return httpx.Response(status_code=503, request=httpx.Request("POST", "https://x"))

    monkeypatch.setattr("app.integrations.tts.httpx.AsyncClient", _FailingAsyncClient)
    client = AzureSpeechTTSClient(
        api_key="k", region="southeastasia", endpoint="https://southeastasia.tts.speech.microsoft.com"
    )
    result = await client.synthesize(text="xin chao", lang="vi-VN")
    assert result is None


@pytest.mark.asyncio
async def test_polly_client_returns_none_on_boto_error(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FailingPollyBoto:
        async def __aenter__(self) -> "_FailingPollyBoto":
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def synthesize_speech(self, **_kwargs: Any) -> Any:
            raise RuntimeError("Polly unavailable")

    class _FailingSession:
        def client(self, *_a: Any, **_k: Any) -> _FailingPollyBoto:
            return _FailingPollyBoto()

    client = PollyTTSClient(region="ap-southeast-1")
    client._session = _FailingSession()  # type: ignore[assignment]
    result = await client.synthesize(text="hello", lang="en-US")
    assert result is None


def test_get_tts_client_singleton_override() -> None:
    custom = MockTTSClient()
    set_tts_client(custom)
    assert get_tts_client() is custom
