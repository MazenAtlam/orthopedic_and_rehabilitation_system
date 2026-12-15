"""B3.6 backup and restore: dump, verify, detect tampering, restore into a copy."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text

from scripts import backup


@pytest.fixture
def database_url(app):
    return os.environ["ORTHO_TEST_DATABASE_URL"]


def test_backup_verify_and_restore_into_a_fresh_database(database_url, tmp_path, app):
    folder = backup.create(database_url, tmp_path, orthanc=None)
    manifest = (folder / "manifest.json").read_text(encoding="utf-8")
    assert '"alembic_revision"' in manifest and '"patient"' in manifest
    assert backup.verify(folder) == []

    # A restore target that is not the live test database.
    name = f"hcis_restore_{uuid.uuid4().hex[:8]}"
    admin = create_engine(database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    target = database_url.rsplit("/", 1)[0] + "/" + name
    try:
        with create_engine(target, isolation_level="AUTOCOMMIT").connect() as c:
            c.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
        result = backup.restore(folder, target, orthanc=None)
        assert result["row_count_differences"] == {}
        engine = create_engine(target)
        with engine.connect() as c:
            assert c.execute(text("SELECT count(*) FROM patient")).scalar_one() >= 3
        engine.dispose()
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()

    (folder / "database.dump").write_bytes(b"tampered")
    assert backup.verify(folder) == ["hash mismatch database.dump"]
    with pytest.raises(SystemExit, match="damaged backup"):
        backup.restore(folder, target, orthanc=None)
