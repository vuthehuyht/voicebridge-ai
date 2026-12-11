"""Unit tests for AdminPromoRepository (ADM-05 / FR-608)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.wallet import PromoCode, PromoRedemption, WalletPromoGrant
from app.repositories.admin_promo_repository import AdminPromoRepository


async def test_admin_promo_repository_filters_and_campaign_stats(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    u1 = User(id="promo-u1", email="pu1@example.com")
    u2 = User(id="promo-u2", email="pu2@example.com")
    u3 = User(id="promo-u3", email="pu3@example.com")
    db_session.add_all([u1, u2, u3])
    await db_session.flush()

    p_vip = PromoCode(
        code="VIP",
        credit_amount=Decimal("100.00"),
        max_redemptions=10,
        redemptions_count=2,
        is_active=True,
    )
    p_vip_2026 = PromoCode(
        code="VIP_2026",
        credit_amount=Decimal("50.00"),
        max_redemptions=5,
        redemptions_count=1,
        is_active=False,
    )
    p_vipx2026 = PromoCode(
        code="VIPX2026",
        credit_amount=Decimal("50.00"),
        max_redemptions=5,
        redemptions_count=0,
        is_active=True,
    )
    db_session.add_all([p_vip, p_vip_2026, p_vipx2026])
    await db_session.flush()

    db_session.add_all(
        [
            PromoRedemption(
                promo_code_id=p_vip.id, user_id=u1.id, credit_amount=Decimal("100.00")
            ),
            PromoRedemption(
                promo_code_id=p_vip.id, user_id=u2.id, credit_amount=Decimal("100.00")
            ),
            PromoRedemption(
                promo_code_id=p_vip_2026.id, user_id=u3.id, credit_amount=Decimal("50.00")
            ),
            # 100 initial -> 40 remaining active (60 consumed)
            WalletPromoGrant(
                host_id=u1.id,
                initial_credits=Decimal("100.00"),
                remaining_credits=Decimal("40.00"),
                expires_at=now + timedelta(days=10),
                source_reference="promo_VIP_promo-u1",
            ),
            # 100 initial -> already swept expired (remaining=0, expired_credits=25 -> 75 consumed)
            WalletPromoGrant(
                host_id=u2.id,
                initial_credits=Decimal("100.00"),
                remaining_credits=Decimal("0.00"),
                expired_credits=Decimal("25.00"),
                expires_at=now - timedelta(days=1),
                source_reference="promo_VIP_promo-u2",
            ),
            # Unswept expired grant for VIP_2026 (50 initial, 20 remaining -> 30 consumed)
            WalletPromoGrant(
                host_id=u3.id,
                initial_credits=Decimal("50.00"),
                remaining_credits=Decimal("20.00"),
                expires_at=now - timedelta(hours=2),
                source_reference="promo_VIP_2026_promo-u3",
            ),
        ]
    )
    await db_session.commit()

    repo = AdminPromoRepository(session=db_session)

    # SQL LIKE wildcard `_` is escaped: searching `VIP_2026` must not match `VIPX2026`
    escaped_items, escaped_total = await repo.list_promos(q="VIP_2026")
    assert escaped_total == 1
    assert escaped_items[0].code == "VIP_2026"

    # Cross-page isolation: querying ["VIP"] alone must not include promo_VIP_2026_promo-u3
    vip_only_stats = await repo.get_campaign_stats_by_codes(["VIP"], now=now)
    assert vip_only_stats["VIP"]["total_granted"] == Decimal("200.00")
    assert vip_only_stats["VIP"]["active_remaining"] == Decimal("40.00")
    assert vip_only_stats["VIP"]["expired"] == Decimal("25.00")
    assert vip_only_stats["VIP"]["consumed"] == Decimal("135.00")

    both_stats = await repo.get_campaign_stats_by_codes(["VIP", "VIP_2026"], now=now)
    assert both_stats["VIP_2026"]["total_granted"] == Decimal("50.00")
    assert both_stats["VIP_2026"]["expired"] == Decimal("20.00")
    assert both_stats["VIP_2026"]["consumed"] == Decimal("30.00")
