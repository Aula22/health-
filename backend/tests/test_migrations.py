"""The migration builds exactly the schema that `init-db` builds, and can be undone (Phase 7).

Runs on MariaDB/MySQL only, and only when GA_TEST_ROOT_DATABASE_URL names an administrator account of a test server
(the same setting as tests/test_least_privilege.py).
"""
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app import models  # noqa: F401
from app.database import Base

ROOT_URL = os.environ.get("GA_TEST_ROOT_DATABASE_URL")
pytestmark = pytest.mark.skipif(not ROOT_URL, reason="needs a MariaDB/MySQL administrator account (GA_TEST_ROOT_DATABASE_URL)")

BACKEND = Path(__file__).resolve().parent.parent
BY_MIGRATION, BY_INIT = "ga_migrate_check_a", "ga_migrate_check_b"


def _url(database: str) -> str:
    return f"{ROOT_URL.split('/?')[0].rstrip('/')}/{database}?{ROOT_URL.split('/?', 1)[1]}"


@pytest.fixture()
def databases():
    root = create_engine(ROOT_URL, isolation_level="AUTOCOMMIT")
    with root.connect() as c:
        for name in (BY_MIGRATION, BY_INIT):
            c.execute(text(f"DROP DATABASE IF EXISTS {name}"))
            c.execute(text(f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
    yield root
    with root.connect() as c:
        for name in (BY_MIGRATION, BY_INIT):
            c.execute(text(f"DROP DATABASE IF EXISTS {name}"))
    root.dispose()


def _config(database: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _url(database).replace("%", "%%"))
    return cfg


def _shape(root, database: str) -> dict:
    """Everything the database says about its own structure, in a form two databases can be compared by."""
    queries = {
        "tables": "SELECT TABLE_NAME, ENGINE, TABLE_COLLATION FROM information_schema.TABLES WHERE TABLE_SCHEMA=:d AND TABLE_NAME <> 'alembic_version'",
        "columns": "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, EXTRA, COLLATION_NAME FROM information_schema.COLUMNS "
                   "WHERE TABLE_SCHEMA=:d AND TABLE_NAME <> 'alembic_version'",
        "indexes": "SELECT TABLE_NAME, INDEX_NAME, NON_UNIQUE, SEQ_IN_INDEX, COLUMN_NAME FROM information_schema.STATISTICS "
                   "WHERE TABLE_SCHEMA=:d AND TABLE_NAME <> 'alembic_version'",
        "keys": "SELECT TABLE_NAME, CONSTRAINT_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
                "WHERE TABLE_SCHEMA=:d AND TABLE_NAME <> 'alembic_version'",
        "actions": "SELECT TABLE_NAME, CONSTRAINT_NAME, DELETE_RULE, UPDATE_RULE FROM information_schema.REFERENTIAL_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=:d",
        "checks": "SELECT TABLE_NAME, CONSTRAINT_NAME, CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=:d",
    }
    with root.connect() as c:
        return {name: sorted(tuple(str(v) for v in row) for row in c.execute(text(sql), {"d": database})) for name, sql in queries.items()}


def test_the_migration_builds_the_same_schema_as_init_db(databases):
    command.upgrade(_config(BY_MIGRATION), "head")
    engine = create_engine(_url(BY_INIT))
    Base.metadata.create_all(engine)
    engine.dispose()
    migrated, direct = _shape(databases, BY_MIGRATION), _shape(databases, BY_INIT)
    assert len(direct["tables"]) == len(Base.metadata.tables) > 20
    for part in direct:
        assert migrated[part] == direct[part], f"the migration and init-db differ in: {part}"


def test_the_migration_can_be_undone_and_redone(databases):
    cfg = _config(BY_MIGRATION)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    with databases.connect() as c:
        left = [r[0] for r in c.execute(text("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=:d"), {"d": BY_MIGRATION})]
    assert left == ["alembic_version"], left
    command.upgrade(cfg, "head")     # and again
    with databases.connect() as c:
        count = c.execute(text("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=:d"), {"d": BY_MIGRATION}).scalar()
    assert count == len(Base.metadata.tables) + 1


def test_the_models_and_the_migration_have_not_drifted_apart(databases):
    """If a model changes without a new migration, Alembic's own comparison finds a difference."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    command.upgrade(_config(BY_MIGRATION), "head")
    engine = create_engine(_url(BY_MIGRATION))
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata)
    engine.dispose()
    assert differences == [], differences


def test_there_is_exactly_one_migration_head():
    from alembic.script import ScriptDirectory

    heads = ScriptDirectory.from_config(_config(BY_MIGRATION)).get_heads()
    assert len(heads) == 1, f"two migrations branch from the same point: {heads}"


def test_the_sequence_the_compose_file_runs_works_with_two_database_users(databases, monkeypatch, capsys):
    """migrate (owner) -> seed, import listings, create the first administrator, check the configuration (restricted application user)."""
    from app import cli

    owner_user, app_user = "ga_seq_owner", "ga_seq_app"
    with databases.connect() as c:
        for user, rights in ((owner_user, "ALL PRIVILEGES"), (app_user, "SELECT, INSERT, UPDATE, DELETE")):
            c.execute(text(f"DROP USER IF EXISTS '{user}'@'127.0.0.1'"))
            c.execute(text(f"CREATE USER '{user}'@'127.0.0.1' IDENTIFIED BY 'sequence_test_pw_1'"))
            c.execute(text(f"GRANT {rights} ON {BY_MIGRATION}.* TO '{user}'@'127.0.0.1'"))

    def address(user):
        return f"mysql+pymysql://{user}:sequence_test_pw_1@127.0.0.1:3306/{BY_MIGRATION}?charset=utf8mb4"

    try:
        cfg = Config(str(BACKEND / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND / "migrations"))
        cfg.set_main_option("sqlalchemy.url", address(owner_user))
        command.upgrade(cfg, "head")

        for name, value in {"GA_DATABASE_URL": address(app_user), "GA_ENVIRONMENT": "production", "GA_PUBLIC_BASE_URL": "https://www.example.org",
                            "GA_NEW_PASSWORD": "Violet-Harbor-Lantern-42"}.items():
            monkeypatch.setenv(name, value)
        monkeypatch.chdir("/")                                   # no .env file
        cli.main(["seed"])
        cli.main(["org-import", str(BACKEND.parent / "data" / "organizations" / "listings.json"), "--reviewer", "Test Reviewer"])
        cli.main(["create-staff", "--email", "boss@example.org", "--name", "Site Owner", "--role", "admin"])
        cli.main(["purge-expired"])
        capsys.readouterr()
        cli.main(["check-config", "--connect"])
        out = capsys.readouterr().out
        assert "may change the database structure" not in out and "ERROR" not in out and "Configuration checked." in out
        with databases.connect() as c:
            assert c.execute(text(f"SELECT COUNT(*) FROM {BY_MIGRATION}.countries")).scalar() > 190
            assert c.execute(text(f"SELECT COUNT(*) FROM {BY_MIGRATION}.users WHERE role='admin'")).scalar() == 1
    finally:
        with databases.connect() as c:
            for user in (owner_user, app_user):
                c.execute(text(f"DROP USER IF EXISTS '{user}'@'127.0.0.1'"))
