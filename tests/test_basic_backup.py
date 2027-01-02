"""Rozdelené integračné testy – test basic backup."""

import pytest

from tests.basic_helpers import (
    _employee_names,
    _make_sqlite_db,
)


def test_backup_creates_file_next_to_database(tmp_path):
    from app.services.backup_service import create_backup, list_backups

    db_path = tmp_path / "test.db"
    _make_sqlite_db(db_path, ["Anna", "Boris"])

    backup_path = create_backup(db_path, label="test")

    assert backup_path is not None
    assert backup_path.exists()
    assert backup_path.parent == tmp_path / "backups"
    assert _employee_names(backup_path) == ["Anna", "Boris"]

    backups = list_backups(db_path)
    assert len(backups) == 1
    assert backups[0][0] == backup_path


def test_backup_returns_none_when_no_database(tmp_path):
    from app.services.backup_service import create_backup

    db_path = tmp_path / "does_not_exist.db"

    assert create_backup(db_path) is None


def test_restore_backup_brings_back_old_content(tmp_path):
    from app.services.backup_service import create_backup, restore_backup

    db_path = tmp_path / "test.db"
    _make_sqlite_db(db_path, ["Anna", "Boris"])

    backup_path = create_backup(db_path, label="snapshot")

    # Databáza sa medzitým zmení.
    _make_sqlite_db(db_path, ["Zmenený"])

    restore_backup(backup_path.name, db_path)

    assert _employee_names(db_path) == ["Anna", "Boris"]


def test_restore_missing_backup_raises(tmp_path):
    from app.services.backup_service import restore_backup

    db_path = tmp_path / "test.db"
    _make_sqlite_db(db_path, ["Anna"])

    with pytest.raises(FileNotFoundError):
        restore_backup("neexistujuca_zaloha.db", db_path)


@pytest.mark.sqlite_only
def test_admin_backup_route_reports_a_failed_backup(client, monkeypatch):
    """Záloha, ktorá neprejde kontrolou, sa nestiahne - admin dostane
    zrozumiteľnú chybu a nie poškodený súbor."""

    import app.services.backup_service as service

    def failing_backup(path, label=None):
        raise service.BackupError("záloha neprešla kontrolou")

    monkeypatch.setattr(service, "create_backup", failing_backup)

    response = client.get("/admin/backup")

    assert response.status_code == 500
    assert "Zálohu sa nepodarilo vytvoriť" in response.get_data(as_text=True)


@pytest.mark.sqlite_only
def test_admin_backup_route_downloads_database(client):
    response = client.get("/admin/backup")

    assert response.status_code == 200
    assert response.mimetype == "application/x-sqlite3"
    assert response.data[:16] == b"SQLite format 3\x00"
