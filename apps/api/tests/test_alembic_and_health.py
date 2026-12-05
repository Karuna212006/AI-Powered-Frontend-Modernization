import tempfile
from pathlib import Path

from alembic.config import Config

from alembic import command


def test_alembic_upgrade_and_downgrade(monkeypatch) -> None:
    api_root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmpdir:
        db_url = f"sqlite:///{Path(tmpdir) / 'alembic_test.db'}"
        monkeypatch.setenv("DATABASE_URL", db_url)
        from app.core.config import get_settings

        get_settings.cache_clear()
        try:
            cfg = Config(str(api_root / "alembic.ini"))
            cfg.set_main_option("script_location", str(api_root / "alembic"))
            command.upgrade(cfg, "head")
            command.downgrade(cfg, "base")
            command.upgrade(cfg, "head")
        finally:
            get_settings.cache_clear()
