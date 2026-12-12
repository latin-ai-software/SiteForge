import json
import os

import pytest

from lib.data import sophia_db
from lib.data.sophia_db import JsonDocumentStore, SophiaDBDocumentStore
from lib.security.encryption import EncryptionManager


class FakeCursor:
    def __init__(self, documents):
        self.documents = documents
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, parameters):
        if query.startswith("SELECT payload"):
            payload = self.documents.get(parameters[0])
            self.result = (payload,) if payload is not None else None
        elif query.startswith("INSERT INTO"):
            self.documents[parameters[0]] = parameters[1]

    def fetchone(self):
        return self.result


class FakeConnection:
    def __init__(self, documents):
        self.documents = documents

    def cursor(self):
        return FakeCursor(self.documents)

    def close(self):
        pass


def test_load_json_migrates_encrypted_legacy_file(tmp_path, monkeypatch):
    base_path = str(tmp_path)
    legacy_path = tmp_path / "data" / "settings.json"
    expected = {"site_name": "Example", "enabled": True}

    encryption = EncryptionManager(base_path)
    encryption.enable_encryption()
    assert encryption.save_json_file(str(legacy_path), expected)

    documents = {}
    store = SophiaDBDocumentStore.__new__(SophiaDBDocumentStore)
    store.base_path = base_path
    store._offline_since = None
    store._next_recovery_attempt = 0.0
    store._last_recovery_error = None
    store._document_cache = {}
    store._pending_writes = {}
    monkeypatch.setattr(store, "_connect", lambda include_database=True: FakeConnection(documents))

    result = store.load_json("data/settings.json", {})

    assert result == expected
    assert json.loads(documents["data/settings.json"]) == expected
    assert encryption.is_file_encrypted(str(legacy_path))


def test_load_text_preserves_legacy_whitespace_behavior(tmp_path, monkeypatch):
    documents = {"data/theme.txt": json.dumps("  magazine-theme \n")}
    store = SophiaDBDocumentStore.__new__(SophiaDBDocumentStore)
    store.base_path = str(tmp_path)
    store._offline_since = None
    store._next_recovery_attempt = 0.0
    store._last_recovery_error = None
    store._document_cache = {}
    store._pending_writes = {}
    monkeypatch.setattr(store, "_connect", lambda include_database=True: FakeConnection(documents))

    assert store.load_text("data/theme.txt", "") == "magazine-theme"


def test_document_key_rejects_paths_outside_application(tmp_path):
    store = SophiaDBDocumentStore.__new__(SophiaDBDocumentStore)
    store.base_path = str(tmp_path)

    outside_path = os.path.join(str(tmp_path.parent), "outside.json")

    with pytest.raises(ValueError, match="outside the application directory"):
        store._document_key(outside_path)


def test_configure_store_falls_back_to_json_when_sophiadb_is_unavailable(
    tmp_path, monkeypatch, caplog
):
    def unavailable_store(base_path):
        raise RuntimeError("SophiaDB is unsupported on this platform")

    monkeypatch.setattr(sophia_db, "_store", None)
    monkeypatch.setattr(sophia_db, "_TEST_MODE", False)
    monkeypatch.setattr(sophia_db, "SophiaDBDocumentStore", unavailable_store)
    monkeypatch.delenv("SOPHIADB_FALLBACK_TO_JSON", raising=False)

    store = sophia_db.configure_document_store(str(tmp_path))

    assert isinstance(store, JsonDocumentStore)
    assert "using file-based JSON storage instead" in caplog.text
    store.save_json("data/settings.json", {"fallback": True})
    assert store.load_json("data/settings.json", {}) == {"fallback": True}


def test_json_fallback_can_read_encrypted_legacy_documents(tmp_path):
    encryption = EncryptionManager(str(tmp_path))
    encryption.enable_encryption()
    legacy_file = tmp_path / "data" / "settings.json"
    expected = {"site_name": "Legacy site"}
    assert encryption.save_json_file(str(legacy_file), expected)

    store = JsonDocumentStore(str(tmp_path))

    assert store.load_json(str(legacy_file), {}) == expected


def test_configure_store_can_require_sophiadb(tmp_path, monkeypatch):
    def unavailable_store(base_path):
        raise RuntimeError("SophiaDB is unavailable")

    monkeypatch.setattr(sophia_db, "_store", None)
    monkeypatch.setattr(sophia_db, "_TEST_MODE", False)
    monkeypatch.setattr(sophia_db, "SophiaDBDocumentStore", unavailable_store)
    monkeypatch.setenv("SOPHIADB_FALLBACK_TO_JSON", "false")

    with pytest.raises(RuntimeError, match="SophiaDB is unavailable"):
        sophia_db.configure_document_store(str(tmp_path))


def test_worst_case_database_outage_caches_two_minutes_then_stops(
    tmp_path, monkeypatch
):
    store = SophiaDBDocumentStore.__new__(SophiaDBDocumentStore)
    store.base_path = str(tmp_path)
    store._offline_since = 100.0
    store._next_recovery_attempt = 105.0
    store._last_recovery_error = RuntimeError("database process exited")
    store._document_cache = {"data/settings.json": json.dumps({"site_name": "Cached"})}
    store._pending_writes = {}
    now = [219.0]
    recovery_attempts = []

    def failed_recovery():
        if now[0] < store._next_recovery_attempt:
            return False
        recovery_attempts.append(now[0])
        store._next_recovery_attempt = now[0] + 5.0
        return False

    monkeypatch.setattr(sophia_db.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(store, "_attempt_recovery", failed_recovery)

    assert store.load_json("data/settings.json", {}) == {"site_name": "Cached"}
    store.save_json("data/settings.json", {"site_name": "Queued"})
    assert recovery_attempts == [219.0]
    assert json.loads(store._pending_writes["data/settings.json"]) == {
        "site_name": "Queued"
    }

    now[0] = 220.0
    with pytest.raises(sophia_db.SophiaDBUnavailableError, match="two-minute cache window"):
        store.load_json("data/settings.json", {})
    with pytest.raises(sophia_db.SophiaDBUnavailableError, match="two-minute cache window"):
        store.save_json("data/settings.json", {"site_name": "Must stop"})
