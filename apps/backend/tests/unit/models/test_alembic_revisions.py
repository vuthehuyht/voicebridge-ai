"""Guards for the Alembic revision graph that only fail at deploy time otherwise."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_ROOT = Path(__file__).resolve().parents[3]
# alembic_version.version_num is VARCHAR(32): a longer revision id makes `alembic upgrade`
# fail on PostgreSQL while stamping the version, after the migration DDL already ran.
MAX_REVISION_ID_LENGTH = 32


def _alembic_config() -> Config:
    # No ini file on purpose: env.py then skips logging.config.fileConfig, which would disable
    # every existing logger and break caplog assertions in tests that run after this module.
    config = Config()
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def _script_directory() -> ScriptDirectory:
    return ScriptDirectory.from_config(_alembic_config())


def test_revision_ids_fit_alembic_version_column() -> None:
    too_long = [
        rev.revision
        for rev in _script_directory().walk_revisions()
        if len(rev.revision) > MAX_REVISION_ID_LENGTH
    ]
    assert too_long == []


def test_revision_graph_has_single_head() -> None:
    assert len(_script_directory().get_heads()) == 1


def _offline_upgrade_sql(revision_range: str, capsys: pytest.CaptureFixture[str]) -> str:
    command.upgrade(_alembic_config(), revision_range, sql=True)
    return capsys.readouterr().out


def test_flush_token_migration_can_rerun_after_partial_commit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The CONCURRENTLY index runs in an autocommit block, which commits every earlier migration
    # and this one's columns. If a later step of the same `alembic upgrade` fails, the database
    # keeps those columns while alembic_version still says 0008, so a retry must not fail on them.
    sql = _offline_upgrade_sql("0008_wallet_promo_grants:0009_usage_ledger_flush_token", capsys)

    assert "ADD COLUMN IF NOT EXISTS flush_token" in sql
    assert "ADD COLUMN IF NOT EXISTS journal_seqs" in sql
    assert "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_usage_ledger_flush_token" in sql
    assert "conname = 'uq_usage_ledger_flush_token'" in sql
    # A crashed CONCURRENTLY build leaves an INVALID index that IF NOT EXISTS would keep.
    assert "indisvalid" in sql


def test_transcript_share_links_migration_creates_table(
    capsys: pytest.CaptureFixture[str],
) -> None:
    sql = _offline_upgrade_sql("0012_ai_summary:0013_transcript_share_links", capsys)

    assert "CREATE TABLE transcript_share_links" in sql
    assert "token_hash" in sql


def test_custom_vocabulary_migration_drops_table_column_and_entitlements(
    capsys: pytest.CaptureFixture[str],
) -> None:
    sql = _offline_upgrade_sql("0013_transcript_share_links:0014_drop_custom_vocabulary", capsys)

    # Guarded so a retried upgrade after a partial run does not fail.
    assert "ALTER TABLE rooms DROP COLUMN IF EXISTS vocabulary_id" in sql
    assert "DROP TABLE IF EXISTS custom_vocabularies" in sql
    assert "entitlements - 'maxCustomVocabs' - 'maxTermsPerVocab'" in sql


def test_promo_strict_checks_migration_tightens_constraint(
    capsys: pytest.CaptureFixture[str],
) -> None:
    sql = _offline_upgrade_sql(
        "0019_stripe_discount_promo_codes:0020_promo_codes_strict_checks", capsys
    )

    assert "DROP CONSTRAINT ck_promo_codes_type_fields" in sql
    assert "discount_value <= 100" in sql
    assert "duration_in_months BETWEEN 1 AND 12" in sql
    assert "SET DEFAULT '0.0000'" in sql


def test_stripe_discount_downgrade_deactivates_stripe_codes_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    command.downgrade(
        _alembic_config(),
        "0019_stripe_discount_promo_codes:0018_time_based_room_pricing",
        sql=True,
    )
    sql = capsys.readouterr().out

    deactivate = sql.index("SET is_active = FALSE WHERE promo_type = 'STRIPE_DISCOUNT'")
    assert deactivate < sql.index("DROP COLUMN promo_type")
