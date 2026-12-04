"""Unit tests for Amazon Translate integration and offline mock."""

from __future__ import annotations

from typing import Any

import pytest

from app.integrations.translate import (
    AwsTranslateClient,
    MockTranslateClient,
    close_translate_client,
    get_translate_client,
    init_translate_client,
    normalize_translate_language_code,
    set_translate_client,
)


class _FakeAiobotoTranslateClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def __aenter__(self) -> _FakeAiobotoTranslateClient:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def translate_text(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        return {"TranslatedText": f"tr({kwargs['TargetLanguageCode']}): {kwargs['Text']}"}


class _FakeAiobotoSession:
    def __init__(self, client: _FakeAiobotoTranslateClient) -> None:
        self._client = client

    def client(
        self, service_name: str, region_name: str, config: Any = None
    ) -> _FakeAiobotoTranslateClient:
        assert service_name == "translate"
        assert region_name == "ap-southeast-1"
        assert config is not None and config.max_pool_connections == 50
        return self._client


def test_normalize_translate_language_code() -> None:
    assert normalize_translate_language_code("vi-VN") == "vi"
    assert normalize_translate_language_code("en-US") == "en"
    assert normalize_translate_language_code("ja-JP") == "ja"
    assert normalize_translate_language_code("zh-TW") == "zh-TW"
    assert normalize_translate_language_code("pt-BR") == "pt"


@pytest.mark.asyncio
async def test_mock_translate_client_records_calls_and_errors() -> None:
    client = MockTranslateClient(raise_for_langs={"ja-JP"})
    translated = await client.translate_text(
        text="Xin chào",
        source_lang="vi-VN",
        target_lang="en-US",
        terminology_names=["tech-terms"],
    )
    assert translated == "[en-US] Xin chào"
    assert len(client.calls) == 1
    assert client.calls[0]["terminology_names"] == ["tech-terms"]

    with pytest.raises(RuntimeError, match="ja-JP"):
        await client.translate_text(text="Xin chào", source_lang="vi-VN", target_lang="ja-JP")


@pytest.mark.asyncio
async def test_aws_translate_client_uses_aioboto3_async_context() -> None:
    fake_boto = _FakeAiobotoTranslateClient()
    aws_client = AwsTranslateClient(region="ap-southeast-1")
    aws_client._session = _FakeAiobotoSession(fake_boto)  # type: ignore[assignment]

    result = await aws_client.translate_text(
        text="Xin chào mọi người",
        source_lang="vi-VN",
        target_lang="en-US",
        terminology_names=["glossary-1"],
    )
    assert result == "tr(en): Xin chào mọi người"
    assert fake_boto.calls == [
        {
            "Text": "Xin chào mọi người",
            "SourceLanguageCode": "vi",
            "TargetLanguageCode": "en",
            "TerminologyNames": ["glossary-1"],
        }
    ]


def test_get_translate_client_singleton_override() -> None:
    custom = MockTranslateClient()
    set_translate_client(custom)
    assert get_translate_client() is custom


def test_get_translate_client_uses_aws_in_production_without_static_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from app.integrations import translate as translate_mod

    monkeypatch.setattr(translate_mod, "_translate_instance", None)
    monkeypatch.setattr(
        translate_mod,
        "get_settings",
        lambda: SimpleNamespace(
            env="production",
            aws_region="ap-southeast-1",
            aws_access_key_id=None,
            aws_secret_access_key=None,
        ),
    )
    client = get_translate_client()
    assert isinstance(client, AwsTranslateClient)
    set_translate_client(MockTranslateClient())


def test_translateclient_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    import inspect

    from app.integrations.translate import AwsTranslateClient, MockTranslateClient, TranslateClient

    with pytest.raises(TypeError):
        TranslateClient()  # type: ignore[abstract]
    for impl in (MockTranslateClient, AwsTranslateClient):
        assert issubclass(impl, TranslateClient)
        assert not inspect.isabstract(impl)


@pytest.mark.asyncio
async def test_aws_translate_client_reuses_single_client_across_concurrent_calls() -> None:
    import asyncio

    entered = 0
    exited = 0

    class _CountingSession:
        def client(self, service_name: str, region_name: str, config: Any = None) -> Any:
            assert service_name == "translate"
            assert region_name == "ap-southeast-1"
            assert config is not None and config.max_pool_connections == 50

            class _Ctx:
                async def __aenter__(self_inner) -> _FakeAiobotoTranslateClient:
                    nonlocal entered
                    entered += 1
                    await asyncio.sleep(0.01)
                    return fake_boto

                async def __aexit__(self_inner, *_args: object) -> None:
                    nonlocal exited
                    exited += 1

            return _Ctx()

    fake_boto = _FakeAiobotoTranslateClient()
    aws_client = AwsTranslateClient(region="ap-southeast-1")
    aws_client._session = _CountingSession()  # type: ignore[assignment]

    results = await asyncio.gather(
        aws_client.translate_text(text="Một", source_lang="vi-VN", target_lang="en-US"),
        aws_client.translate_text(text="Hai", source_lang="vi-VN", target_lang="ja-JP"),
        aws_client.translate_text(text="Ba", source_lang="vi-VN", target_lang="ko-KR"),
    )
    assert len(results) == 3
    assert entered == 1
    assert exited == 0

    await aws_client.aclose()
    assert exited == 1
    # Second aclose() is idempotent
    await aws_client.aclose()
    assert exited == 1


@pytest.mark.asyncio
async def test_aws_translate_client_rolls_back_and_retries_after_startup_failure() -> None:
    attempts = 0
    fake_boto = _FakeAiobotoTranslateClient()

    class _FlakySession:
        def client(self, *_a: Any, **_k: Any) -> Any:
            class _Ctx:
                async def __aenter__(self_inner) -> _FakeAiobotoTranslateClient:
                    nonlocal attempts
                    attempts += 1
                    if attempts == 1:
                        raise RuntimeError("connect failed")
                    return fake_boto

                async def __aexit__(self_inner, *_args: object) -> None:
                    return None

            return _Ctx()

    aws_client = AwsTranslateClient(region="ap-southeast-1")
    aws_client._session = _FlakySession()  # type: ignore[assignment]

    with pytest.raises(RuntimeError, match="connect failed"):
        await aws_client.startup()
    assert aws_client._client is None
    assert aws_client._exit_stack is None

    res = await aws_client.translate_text(text="Chao", source_lang="vi-VN", target_lang="en-US")
    assert res == "tr(en): Chao"
    assert attempts == 2
    await aws_client.aclose()


@pytest.mark.asyncio
async def test_init_and_close_translate_client_lifecycle() -> None:
    from unittest.mock import AsyncMock

    from app.integrations import translate as translate_mod
    from app.integrations.translate import TranslateClient

    fake_client = AsyncMock(spec=TranslateClient)
    set_translate_client(fake_client)
    try:
        await init_translate_client()
        fake_client.startup.assert_awaited_once()
        await close_translate_client()
        fake_client.aclose.assert_awaited_once()
        assert translate_mod._translate_instance is None
    finally:
        set_translate_client(None)
