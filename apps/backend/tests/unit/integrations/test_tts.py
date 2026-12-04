"""Unit tests for multi-provider TTS integration (Amazon Polly + Azure AI Speech)."""

from __future__ import annotations

from typing import Any

import pytest

from app.integrations.tts import (
    AzureSpeechTTSClient,
    MockTTSClient,
    MultiProviderTTSClient,
    PollyTTSClient,
    close_tts_client,
    get_tts_client,
    init_tts_client,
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
        async def __aenter__(self) -> _FailingPollyBoto:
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


@pytest.mark.asyncio
async def test_polly_client_truncates_text_over_the_3000_character_limit() -> None:
    calls: list[dict[str, Any]] = []

    class _FakeAudioStream:
        async def read(self) -> bytes:
            return b"audio"

    class _RecordingPollyBoto:
        async def __aenter__(self) -> _RecordingPollyBoto:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def synthesize_speech(self, **kwargs: Any) -> Any:
            calls.append(kwargs)
            return {"AudioStream": _FakeAudioStream()}

    class _RecordingSession:
        def client(self, *_a: Any, **_k: Any) -> _RecordingPollyBoto:
            return _RecordingPollyBoto()

    client = PollyTTSClient(region="ap-southeast-1")
    client._session = _RecordingSession()  # type: ignore[assignment]

    long_text = "a" * 3500
    result = await client.synthesize(text=long_text, lang="en-US")

    assert result == b"audio"
    assert len(calls) == 1
    assert len(calls[0]["Text"]) == 3000


def test_get_tts_client_singleton_override() -> None:
    custom = MockTTSClient()
    set_tts_client(custom)
    assert get_tts_client() is custom


@pytest.mark.asyncio
async def test_azure_speech_client_fails_fast_without_making_a_request_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []

    class _UnexpectedAsyncClient:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            calls.append("constructed")

    monkeypatch.setattr("app.integrations.tts.httpx.AsyncClient", _UnexpectedAsyncClient)

    missing_key = AzureSpeechTTSClient(api_key="", region="southeastasia", endpoint="https://x")
    assert await missing_key.synthesize(text="xin chao", lang="vi-VN") is None

    missing_endpoint = AzureSpeechTTSClient(api_key="k", region="southeastasia", endpoint="")
    assert await missing_endpoint.synthesize(text="xin chao", lang="vi-VN") is None
    await missing_key.startup()
    await missing_endpoint.startup()

    assert calls == []


def test_ttsclient_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    import inspect

    from app.integrations.tts import (
        AzureSpeechTTSClient,
        MockTTSClient,
        MultiProviderTTSClient,
        PollyTTSClient,
        TTSClient,
    )

    with pytest.raises(TypeError):
        TTSClient()  # type: ignore[abstract]
    for impl in (MockTTSClient, PollyTTSClient, AzureSpeechTTSClient, MultiProviderTTSClient):
        assert issubclass(impl, TTSClient)
        assert not inspect.isabstract(impl)


@pytest.mark.asyncio
async def test_polly_client_reuses_single_client_and_closes_on_aclose() -> None:
    import asyncio

    entered = 0
    exited = 0

    class _FakeAudioStream:
        async def read(self) -> bytes:
            return b"mp3-bytes"

    class _FakePollyBoto:
        async def synthesize_speech(self, **_kwargs: Any) -> Any:
            return {"AudioStream": _FakeAudioStream()}

    class _CountingSession:
        def client(self, *_a: Any, **_k: Any) -> Any:
            class _Ctx:
                async def __aenter__(self_inner) -> _FakePollyBoto:
                    nonlocal entered
                    entered += 1
                    await asyncio.sleep(0.01)
                    return _FakePollyBoto()

                async def __aexit__(self_inner, *_args: object) -> None:
                    nonlocal exited
                    exited += 1

            return _Ctx()

    client = PollyTTSClient(region="ap-southeast-1")
    client._session = _CountingSession()  # type: ignore[assignment]

    res = await asyncio.gather(
        client.synthesize(text="One", lang="en-US"),
        client.synthesize(text="Two", lang="ja-JP"),
    )
    assert res == [b"mp3-bytes", b"mp3-bytes"]
    assert entered == 1
    assert exited == 0

    await client.aclose()
    assert exited == 1


@pytest.mark.asyncio
async def test_azure_speech_client_reuses_http_client_and_respects_ownership() -> None:
    import httpx

    requests_seen = 0

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal requests_seen
        requests_seen += 1
        return httpx.Response(200, content=b"azure-mp3")

    external = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        borrowed = AzureSpeechTTSClient(
            api_key="k",
            region="southeastasia",
            endpoint="https://southeastasia.tts.speech.microsoft.com",
            http_client=external,
        )
        assert await borrowed.synthesize(text="Xin chao", lang="vi-VN") == b"azure-mp3"
        assert await borrowed.synthesize(text="Tam biet", lang="vi-VN") == b"azure-mp3"
        assert requests_seen == 2
        await borrowed.aclose()
        assert external.is_closed is False
    finally:
        await external.aclose()

    owned = AzureSpeechTTSClient(
        api_key="k",
        region="southeastasia",
        endpoint="https://southeastasia.tts.speech.microsoft.com",
    )
    await owned.startup()
    assert owned._client is not None and owned._client.is_closed is False
    internal = owned._client
    await owned.aclose()
    assert internal.is_closed is True
    # Idempotent second close
    await owned.aclose()


@pytest.mark.asyncio
async def test_multi_provider_aclose_isolates_provider_errors() -> None:
    from unittest.mock import AsyncMock

    from app.integrations.tts import TTSClient

    polly = AsyncMock(spec=TTSClient)
    polly.aclose = AsyncMock(side_effect=RuntimeError("polly close error"))
    azure = AsyncMock(spec=TTSClient)
    multi = MultiProviderTTSClient(polly_client=polly, azure_client=azure)

    await multi.aclose()
    polly.aclose.assert_awaited_once()
    azure.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_multi_provider_and_tts_lifecycle_helpers() -> None:
    from unittest.mock import AsyncMock

    from app.integrations import tts as tts_mod
    from app.integrations.tts import TTSClient

    polly = AsyncMock(spec=TTSClient)
    azure = AsyncMock(spec=TTSClient)
    multi = MultiProviderTTSClient(polly_client=polly, azure_client=azure)
    set_tts_client(multi)
    try:
        await init_tts_client()
        polly.startup.assert_awaited_once()
        azure.startup.assert_awaited_once()
        await close_tts_client()
        polly.aclose.assert_awaited_once()
        azure.aclose.assert_awaited_once()
        assert tts_mod._tts_instance is None
    finally:
        set_tts_client(None)
