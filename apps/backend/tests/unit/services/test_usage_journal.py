"""Unit tests for the Redis usage journal (app.services.usage_journal)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import fakeredis.aioredis

from app.services.billing_engine import RedisWalletLedger
from app.services.usage_journal import (
    USAGE_JOURNAL_TTL_SECONDS,
    JournalBatch,
    UsageJournal,
    usage_journal_inflight_key,
    usage_journal_key,
    usage_journal_seq_key,
)
from app.services.wallet_service import wallet_redis_key

T0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC)


def _batch(seq: int, *, credits: str = "0.55", start: int = 0, end: int = 1) -> JournalBatch:
    return JournalBatch(
        seq=seq,
        started_at=T0 + timedelta(seconds=start),
        ended_at=T0 + timedelta(seconds=end),
        credits=Decimal(credits),
        audio_seconds=Decimal("6.0"),
        mt_chars=100,
        mt_partial_chars=40,
        tts_chars=0,
        listener_seconds=2,
        fanout_events=0,
    )


async def _seeded_ledger() -> tuple[fakeredis.aioredis.FakeRedis, RedisWalletLedger]:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset(
        wallet_redis_key("h"),
        mapping={"promo": "0.00", "plan": "10.00", "topup": "0.00", "total": "10.00"},
    )
    return redis, RedisWalletLedger(redis)


def test_keys_share_the_wallet_hash_slot() -> None:
    for key in (
        usage_journal_key("h1", "rm"),
        usage_journal_inflight_key("h1", "rm"),
        usage_journal_seq_key("h1", "rm"),
    ):
        assert key.startswith("wallet:{h1}:")


def test_batch_increments_are_exact_integers_and_skip_zero_fields() -> None:
    assert _batch(1, credits="0.07").increments() == [
        "credits_cents",
        "7",
        "audio_us",
        "6000000",
        "mt_chars",
        "100",
        "mt_partial_chars",
        "40",
        "listener_seconds",
        "2",
    ]


async def test_journal_write_and_deduction_happen_together_and_resends_are_skipped() -> None:
    redis, ledger = await _seeded_ledger()

    first = await ledger.deduct_and_journal("h", "rm", "sess", _batch(1))
    # A lost reply makes the session resend the same batch: nothing is applied twice.
    again = await ledger.deduct_and_journal("h", "rm", "sess", _batch(1))

    assert first.state is not None and first.state.plan == Decimal("9.45")
    assert again.state is not None and again.state.plan == Decimal("9.45")
    # Only a session's first batch finds no seq recorded for it.
    assert (first.seq_missing, again.seq_missing) == (True, False)
    assert (first.claimed_seq, again.claimed_seq) == (0, 0)
    journal = await redis.hgetall(usage_journal_key("h", "rm"))
    assert journal["credits_cents"] == "55"
    assert journal["audio_us"] == "6000000"
    assert 0 < await redis.ttl(usage_journal_key("h", "rm")) <= USAGE_JOURNAL_TTL_SECONDS
    await redis.aclose()


async def test_journal_is_written_even_when_the_wallet_key_is_missing() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    write = await RedisWalletLedger(redis).deduct_and_journal("h", "rm", "sess", _batch(1))

    assert write.state is None
    assert await redis.hget(usage_journal_key("h", "rm"), "credits_cents") == "55"
    assert not await redis.exists(wallet_redis_key("h"))
    await redis.aclose()


async def test_journal_only_rewrite_does_not_deduct() -> None:
    redis, ledger = await _seeded_ledger()

    write = await ledger.deduct_and_journal("h", "rm", "sess", _batch(1), deduct=False)

    assert write.state is not None and write.state.plan == Decimal("10.00")
    assert await redis.hget(usage_journal_key("h", "rm"), "credits_cents") == "55"
    await redis.aclose()


async def test_claim_spans_the_metered_batches_and_ack_needs_the_claim_token() -> None:
    redis, ledger = await _seeded_ledger()
    journal = UsageJournal(redis)
    assert await journal.claim("h", "rm") is None

    await ledger.deduct_and_journal("h", "rm", "sess", _batch(1, start=0, end=1))
    await ledger.deduct_and_journal("h", "rm", "sess", _batch(2, credits="0.10", start=1, end=2))
    claim = await journal.claim("h", "rm")

    assert claim is not None and not claim.resumed
    assert (claim.start_time, claim.end_time) == (T0, T0 + timedelta(seconds=2))
    assert claim.credits == Decimal("0.65")
    assert claim.audio_seconds == Decimal("12")
    assert (claim.mt_chars, claim.mt_partial_chars, claim.listener_seconds) == (200, 80, 4)
    assert not await redis.exists(usage_journal_key("h", "rm"))

    # Until it is acked, the claim is handed out again instead of a new one.
    await ledger.deduct_and_journal("h", "rm", "sess", _batch(3, credits="0.20"))
    resumed = await journal.claim("h", "rm")
    assert resumed is not None and resumed.resumed and resumed.token == claim.token

    await journal.ack("h", "rm", "another-token")
    assert await redis.exists(usage_journal_inflight_key("h", "rm"))
    await journal.ack("h", "rm", claim.token)
    assert not await redis.exists(usage_journal_inflight_key("h", "rm"))

    # Usage journaled while the claim was in flight is the next claim.
    following = await journal.claim("h", "rm")
    assert following is not None and following.credits == Decimal("0.20")
    await redis.aclose()


async def test_reply_flags_a_session_whose_seq_was_lost() -> None:
    redis, ledger = await _seeded_ledger()
    await ledger.deduct_and_journal("h", "rm", "sess", _batch(1))
    await redis.delete(usage_journal_seq_key("h", "rm"), usage_journal_key("h", "rm"))

    write = await ledger.deduct_and_journal("h", "rm", "sess", _batch(2))

    assert write.seq_missing is True
    await redis.aclose()


async def test_claim_records_the_highest_seq_it_took_from_each_session() -> None:
    redis, ledger = await _seeded_ledger()
    journal = UsageJournal(redis)
    assert await journal.has_unflushed("h", "rm") is False
    await ledger.deduct_and_journal("h", "rm", "sess-a", _batch(1))
    await ledger.deduct_and_journal("h", "rm", "sess-a", _batch(2))
    await ledger.deduct_and_journal("h", "rm", "sess-b", _batch(7))
    assert await journal.has_unflushed("h", "rm") is True

    claim = await journal.claim("h", "rm")

    assert claim is not None and claim.session_seqs == {"sess-a": 2, "sess-b": 7}
    # Every session learns on its next batch which of its batches a claim now holds.
    after = await ledger.deduct_and_journal("h", "rm", "sess-a", _batch(3))
    assert after.claimed_seq == 2
    assert await journal.has_unflushed("h", "rm") is True
    await redis.aclose()


async def test_journal_tracks_peak_listeners_max_and_accumulates_language_seconds() -> None:
    redis, ledger = await _seeded_ledger()
    journal = UsageJournal(redis)

    b1 = JournalBatch(
        seq=1,
        started_at=T0,
        ended_at=T0 + timedelta(seconds=1),
        credits=Decimal("0.01"),
        audio_seconds=Decimal("1.0"),
        mt_chars=0,
        mt_partial_chars=0,
        tts_chars=0,
        listener_seconds=5,
        fanout_events=0,
        peak_listeners=5,
        language_listener_seconds={"en-US": 3, "ja-JP": 2},
    )
    b2 = JournalBatch(
        seq=2,
        started_at=T0 + timedelta(seconds=1),
        ended_at=T0 + timedelta(seconds=2),
        credits=Decimal("0.01"),
        audio_seconds=Decimal("1.0"),
        mt_chars=0,
        mt_partial_chars=0,
        tts_chars=0,
        listener_seconds=2,
        fanout_events=0,
        peak_listeners=2,
        language_listener_seconds={"en-US": 2},
    )
    await ledger.deduct_and_journal("h", "rm", "sess", b1)
    await ledger.deduct_and_journal("h", "rm", "sess", b2)

    claim = await journal.claim("h", "rm")
    assert claim is not None
    # Peak is max(5, 2) = 5, never summed; language seconds are summed across ticks.
    assert claim.peak_listeners == 5
    assert claim.language_listener_seconds == {"en-US": 5, "ja-JP": 2}
    await redis.aclose()


async def test_resumed_claim_after_crash_preserves_peak_and_language_seconds() -> None:
    redis, ledger = await _seeded_ledger()
    journal = UsageJournal(redis)

    b1 = JournalBatch(
        seq=1,
        started_at=T0,
        ended_at=T0 + timedelta(seconds=1),
        credits=Decimal("0.01"),
        audio_seconds=Decimal("1.0"),
        mt_chars=0,
        mt_partial_chars=0,
        tts_chars=0,
        listener_seconds=6,
        fanout_events=0,
        peak_listeners=6,
        language_listener_seconds={"en-US": 4, "ja-JP": 2},
    )
    await ledger.deduct_and_journal("h", "rm", "sess", b1)

    first_claim = await journal.claim("h", "rm")
    assert first_claim is not None and first_claim.resumed is False

    # Simulate worker crash before ack(): next claim returns resumed=True with exact metrics.
    resumed_claim = await journal.claim("h", "rm")
    assert resumed_claim is not None
    assert resumed_claim.resumed is True
    assert resumed_claim.token == first_claim.token
    assert resumed_claim.peak_listeners == 6
    assert resumed_claim.language_listener_seconds == {"en-US": 4, "ja-JP": 2}
    await redis.aclose()
