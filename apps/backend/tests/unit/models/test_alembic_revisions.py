"""Guards for the Alembic revision graph that only fail at deploy time otherwise."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_ROOT = Path(__file__).resolve().parents[3]
# alembic_version.version_num is VARCHAR(32): a longer revision id makes `alembic upgrade`
# fail on PostgreSQL while stamping the version, after the migration DDL already ran.
MAX_REVISION_ID_LENGTH = 32


def _script_directory() -> ScriptDirectory:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return ScriptDirectory.from_config(config)


def test_revision_ids_fit_alembic_version_column() -> None:
    too_long = [
        rev.revision
        for rev in _script_directory().walk_revisions()
        if len(rev.revision) > MAX_REVISION_ID_LENGTH
    ]
    assert too_long == []


def test_revision_graph_has_single_head() -> None:
    assert len(_script_directory().get_heads()) == 1
