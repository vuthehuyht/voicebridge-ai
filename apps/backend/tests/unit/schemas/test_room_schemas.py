"""Unit tests for Room Request & Response Pydantic v2 Schemas (app.schemas.*.room)."""

import pytest
from pydantic import ValidationError

from app.schemas.requests.room import (
    CreateRoomRequest,
    JoinRoomRequest,
    UpdateRoomLanguagesRequest,
)


def test_create_room_request_validation_and_deduplication() -> None:
    req = CreateRoomRequest(
        title="  AI Summit  ",
        mode="BROADCAST",
        sourceLang="vi-VN",
        targetLangs=["en-US", "ja-JP", "en-US"],
        passcode="  4321 ",
    )
    assert req.title == "AI Summit"
    assert req.target_langs == ["en-US", "ja-JP"]
    assert req.passcode == "4321"

    # Source language cannot appear in target languages
    with pytest.raises(ValidationError, match="must not include the source language"):
        CreateRoomRequest(
            title="Bad Langs",
            mode="BROADCAST",
            sourceLang="vi-VN",
            targetLangs=["vi-VN", "en-US"],
        )

    # 1_ON_1 mode enforces exactly 1 target language
    with pytest.raises(ValidationError, match="exactly 1 target language"):
        CreateRoomRequest(
            title="Too Many Targets",
            mode="1_ON_1",
            sourceLang="vi-VN",
            targetLangs=["en-US", "ja-JP"],
        )


def test_join_and_update_languages_validation() -> None:
    with pytest.raises(ValidationError, match="Display name must not be empty"):
        JoinRoomRequest(roomCode="849-201", displayName="   ")

    upd = UpdateRoomLanguagesRequest(targetLangs=["en-US", "en-US", "ko-KR"])
    assert upd.target_langs == ["en-US", "ko-KR"]


def test_transcript_segment_response_serializes_session_relative_timing() -> None:
    from app.schemas.responses.room import TranscriptSegmentResponse

    base = {
        "segmentId": "seg-1",
        "seqStart": 1,
        "seqEnd": 3,
        "isFinal": True,
        "sourceLang": "vi-VN",
        "sourceText": "Xin chào",
        "targetLang": "en-US",
        "translatedText": "Hello",
        "ts": 1000,
    }

    timed = TranscriptSegmentResponse.model_validate(
        {**base, "startTimeMs": 140_000, "endTimeMs": 143_500}
    ).model_dump()
    legacy = TranscriptSegmentResponse.model_validate(base).model_dump()

    assert timed["startTimeMs"] == 140_000
    assert timed["endTimeMs"] == 143_500
    assert legacy["startTimeMs"] is None
    assert legacy["endTimeMs"] is None


def test_transcript_download_response_serializes_camel_case() -> None:
    from app.schemas.responses.room import TranscriptDownloadResponse

    res = TranscriptDownloadResponse(
        download_url="https://cdn.example.com/transcripts/rm/transcript.txt",
        expires_in_sec=3600,
    ).model_dump(by_alias=True)
    assert res == {
        "downloadUrl": "https://cdn.example.com/transcripts/rm/transcript.txt",
        "expiresInSec": 3600,
    }


def test_transcript_segment_response_defaults_backfill_to_false() -> None:
    from app.schemas.responses.room import TranscriptSegmentResponse

    base = {
        "segmentId": "seg-1",
        "seqStart": 1,
        "seqEnd": 3,
        "isFinal": True,
        "sourceLang": "vi-VN",
        "sourceText": "Xin chao",
        "targetLang": "en-US",
        "translatedText": "Hello",
        "ts": 1000,
    }

    assert TranscriptSegmentResponse.model_validate(base).backfill is False
    assert TranscriptSegmentResponse.model_validate({**base, "backfill": True}).backfill is True
