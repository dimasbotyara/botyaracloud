import io
import zipfile
from pathlib import Path

import pytest

import app as app_module
import database
import utils


@pytest.fixture
def vault_root(tmp_path, monkeypatch):
    root = tmp_path / "vaults"
    root.mkdir()
    monkeypatch.setattr(utils, "VAULTS_DIR", str(root))
    return root


@pytest.fixture
def client(vault_root, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(vault_root.parent / "settings.db"))
    database.init_db()
    return app_module.app.test_client()


def test_safe_join_rejects_parent_and_external_symlinks(vault_root):
    outside = vault_root.parent / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    (vault_root / "external").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError):
        utils.safe_join("../outside/secret.txt")
    with pytest.raises(ValueError):
        utils.safe_join("external/secret.txt")


def test_listing_and_vaults_hide_external_symlinks(vault_root):
    (vault_root / ".gitkeep").touch()
    outside = vault_root.parent / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    shared = vault_root / "shared"
    shared.mkdir()
    (shared / "visible.txt").write_text("visible", encoding="utf-8")
    (shared / "external.txt").symlink_to(outside / "secret.txt")
    (vault_root / "external-vault").symlink_to(outside, target_is_directory=True)

    assert [entry["name"] for entry in utils.list_directory("")["entries"]] == ["shared"]
    listing = utils.list_directory("shared")
    assert [entry["name"] for entry in listing["entries"]] == ["visible.txt"]
    assert [vault["name"] for vault in utils.list_vaults()] == ["shared"]


def test_file_and_zip_endpoints_do_not_escape_vault(client, vault_root):
    outside = vault_root.parent / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    shared = vault_root / "shared"
    shared.mkdir()
    (shared / "visible.txt").write_text("visible", encoding="utf-8")
    (shared / "second.txt").write_text("second", encoding="utf-8")
    (shared / "external.txt").symlink_to(outside / "secret.txt")

    response = client.get("/api/download/shared/external.txt")
    assert response.status_code == 400

    response = client.get("/api/download-zip/shared")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        assert set(archive.namelist()) == {"visible.txt", "second.txt"}
        assert archive.read("visible.txt") == b"visible"
        assert archive.read("second.txt") == b"second"

    response = client.get("/api/zip-size/shared")
    assert response.status_code == 200
    assert response.json["files_count"] == 2


def test_settings_api_handles_non_object_and_filters_bad_values(client):
    response = client.post("/api/settings", json=["not", "an", "object"])
    assert response.status_code == 200
    assert response.json["language"] == "auto"

    response = client.post(
        "/api/settings",
        json={"language": ["ru"], "view_mode": "grid", "ignored": "value"},
    )
    assert response.status_code == 200
    assert response.json["view_mode"] == "grid"
    assert response.json["language"] == "auto"
    assert "ignored" not in response.json


def test_search_reports_missing_base(client, vault_root):
    response = client.get("/api/search?q=file&path=missing")
    assert response.status_code == 404
    assert response.json == {"error": "not_found"}
