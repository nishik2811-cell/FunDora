from pathlib import Path
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from app.db import database
from app.models import Base


def test_migrations_match_models_and_upgrade_existing_rows(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DR_DATABASE_URL", url)
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    command.upgrade(config, "0002")
    engine, _ = database(url)
    with engine.begin() as connection:
        connection.exec_driver_sql("INSERT INTO users VALUES ('u','u','User','unused','reviewer',1)")
        connection.exec_driver_sql("INSERT INTO screenings (id,owner_id,created_at,status,revision,consent_recorded,review_status,referral_status) VALUES ('s','u','2026-11-18','completed',1,1,'reviewed','seen')")
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT workflow_status FROM screenings WHERE id='s'").scalar() == "completed"
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    engine.dispose()
