import atexit
import hmac
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from threading import RLock

import pymysql


logger = logging.getLogger(__name__)
_store = None
_store_lock = RLock()
_OFFLINE_CACHE_SECONDS = 120
_RECOVERY_INTERVAL_SECONDS = 5
_TEST_MODE = (
    os.environ.get("PYTEST_CURRENT_TEST") is not None
    or "pytest" in sys.modules
    or os.environ.get("CI", "").lower() == "true"
)


class SophiaDBUnavailableError(RuntimeError):
    """Raised when SophiaDB stays unavailable beyond the offline cache window."""


class JsonDocumentStore:
    """File-backed store for tests and SophiaDB startup fallback."""

    def __init__(self, base_path=None):
        self.base_path = os.path.abspath(base_path) if base_path else None

    def _absolute_path(self, path):
        if os.path.isabs(path) or self.base_path is None:
            return os.path.abspath(path)
        return os.path.abspath(os.path.join(self.base_path, path))

    def load_json(self, path, default):
        path = self._absolute_path(path)
        if not os.path.exists(path):
            return default
        if self.base_path is not None:
            from lib.security.encryption import EncryptionManager

            data = EncryptionManager(self.base_path).load_json_file(path)
            return default if data is None else data
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)

    def save_json(self, path, data):
        path = self._absolute_path(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, default=str, ensure_ascii=False)

    def load_text(self, path, default):
        path = self._absolute_path(path)
        if not os.path.exists(path):
            return default
        with open(path, "r", encoding="utf-8") as file:
            return file.read().strip()

    def save_text(self, path, value):
        path = self._absolute_path(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(value)


class SophiaDBDocumentStore:
    """JSON-document persistence over SophiaDB's MySQL-compatible interface."""

    def __init__(self, base_path):
        self.base_path = os.path.abspath(base_path)
        self.data_path = os.path.join(self.base_path, "data")
        self.database = os.environ.get("SOPHIADB_DATABASE", "siteforge")
        self.user = os.environ.get("SOPHIADB_USER", "siteforge_app")
        self.host = os.environ.get("SOPHIADB_HOST", "127.0.0.1")
        self.port = int(os.environ.get("SOPHIADB_PORT", "3306"))
        if not 1 <= self.port <= 65535:
            raise ValueError(f"Invalid SophiaDB port: {self.port}")
        self._process = None
        self._atexit_registered = False
        self._offline_since = None
        self._next_recovery_attempt = 0.0
        self._last_recovery_error = None
        self._document_cache = {}
        self._pending_writes = {}
        self._validate_identifier(self.database)
        self._ensure_local_server()
        try:
            self._initialize_schema()
            self._warm_document_cache()
        except Exception:
            self._stop_local_server()
            raise

    @staticmethod
    def _validate_identifier(identifier):
        if not re.fullmatch(r"[A-Za-z0-9_]+", identifier):
            raise ValueError(f"Invalid SophiaDB identifier: {identifier!r}")

    def _connection_password(self):
        os.makedirs(self.data_path, exist_ok=True)
        key_path = os.path.join(self.data_path, ".sophiadb_auth_key")
        try:
            with open(key_path, "rb") as key_file:
                key = key_file.read()
        except FileNotFoundError:
            key = secrets.token_bytes(32)
            try:
                descriptor = os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                for _ in range(20):
                    with open(key_path, "rb") as key_file:
                        key = key_file.read()
                    if len(key) == 32:
                        break
                    time.sleep(0.05)
            else:
                with os.fdopen(descriptor, "wb") as key_file:
                    key_file.write(key)
        if len(key) != 32:
            raise RuntimeError(f"SophiaDB auth key at {key_path} must contain exactly 32 bytes")
        return hmac.new(key, b"siteforge-sophiadb-mysql-password", "sha256").hexdigest()

    def _connect(self, include_database=True):
        password = os.environ.get("SOPHIADB_PASSWORD") or self._connection_password()
        return pymysql.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=password,
            database=self.database if include_database else None,
            charset="utf8mb4",
            connect_timeout=3,
            autocommit=True,
        )

    def _server_is_listening(self):
        try:
            with socket.create_connection((self.host, self.port), timeout=0.25):
                return True
        except OSError:
            return False

    def _ensure_local_server(self):
        default_auto_start = "true" if os.name == "nt" else "false"
        auto_start_value = os.environ.get("SOPHIADB_AUTO_START", default_auto_start).lower()
        if auto_start_value not in {"1", "true", "yes", "on", "0", "false", "no", "off"}:
            raise ValueError(f"Invalid SOPHIADB_AUTO_START value: {auto_start_value!r}")
        auto_start = auto_start_value in {
            "1",
            "true",
            "yes",
            "on",
        }
        if self._server_is_listening():
            connection = self._connect(include_database=False)
            connection.close()
            return
        if not auto_start:
            raise RuntimeError(
                f"SophiaDB is not accepting connections at {self.host}:{self.port}; "
                "start it or enable SOPHIADB_AUTO_START."
            )
        if os.name != "nt":
            raise RuntimeError(
                "The bundled SophiaDB executable only supports Windows. "
                "Set SOPHIADB_HOST, SOPHIADB_USER, and SOPHIADB_PASSWORD for a running server."
            )
        if self.port != 3306:
            raise RuntimeError("The bundled SophiaDB executable listens on port 3306 only")

        executable = os.path.join(self.base_path, "vendor", "SophiaDB", "sophiaDB-windows-amd64.exe")
        if not os.path.isfile(executable):
            raise FileNotFoundError(f"Bundled SophiaDB executable not found: {executable}")
        if self.host not in {"127.0.0.1", "localhost", "::1"}:
            raise RuntimeError("The bundled SophiaDB instance can only be auto-started for a loopback host")

        os.makedirs(self.data_path, exist_ok=True)
        auth_config_path = None
        log_path = os.path.join(self.data_path, "sophiadb.log")
        auth_password = os.environ.get("SOPHIADB_PASSWORD") or self._connection_password()
        auth_config = {self.user: [{"Password": auth_password, "UserData": self.user}]}
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                suffix=".json",
                prefix="sophiadb-auth-",
                dir=self.data_path,
                delete=False,
            ) as auth_config_file:
                auth_config_path = auth_config_file.name
                json.dump(auth_config, auth_config_file)

            with open(log_path, "ab") as log_file:
                self._process = subprocess.Popen(
                    [
                        executable,
                        "-db",
                        os.path.join(self.data_path, "sophiadb.db"),
                        "-key",
                        os.path.join(self.data_path, "sophiadb.key"),
                        "-mysql_auth_server_static_file",
                        auth_config_path,
                    ],
                    cwd=self.base_path,
                    stdin=subprocess.DEVNULL,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            if not self._atexit_registered:
                atexit.register(self._stop_local_server)
                self._atexit_registered = True

            deadline = time.monotonic() + 15
            last_error = None
            while time.monotonic() < deadline:
                if self._process.poll() is not None:
                    break
                if self._server_is_listening():
                    try:
                        connection = self._connect(include_database=False)
                        connection.close()
                        return
                    except pymysql.MySQLError as exc:
                        last_error = exc
                time.sleep(0.25)

            if self._process.poll() is None:
                self._process.terminate()
                self._process.wait(timeout=5)
            with open(log_path, "r", encoding="utf-8", errors="replace") as log_file:
                startup_log = log_file.read()[-4000:]
            raise RuntimeError(
                f"SophiaDB failed to become ready at {self.host}:{self.port}. "
                f"Last connection error: {last_error!s}. Server log: {startup_log}"
            )
        finally:
            if auth_config_path and os.path.exists(auth_config_path):
                os.remove(auth_config_path)

    def _stop_local_server(self):
        if self._process is None or self._process.poll() is not None:
            return
        try:
            self._process.terminate()
            self._process.wait(timeout=5)
        except OSError:
            return
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait(timeout=5)

    def _initialize_schema(self):
        connection = self._connect(include_database=False)
        try:
            with connection.cursor() as cursor:
                cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{self.database}`")
                cursor.execute(f"USE `{self.database}`")
                cursor.execute(
                    "CREATE TABLE IF NOT EXISTS application_documents ("
                    "document_key VARCHAR(512) NOT NULL PRIMARY KEY, "
                    "payload LONGTEXT NOT NULL)"
                )
        finally:
            connection.close()

    def _warm_document_cache(self):
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT document_key, payload FROM application_documents"
                )
                self._document_cache.update(cursor.fetchall())
        finally:
            connection.close()

    @staticmethod
    def _is_connection_error(exc):
        return isinstance(
            exc,
            (pymysql.err.OperationalError, pymysql.err.InterfaceError, OSError),
        )

    def _mark_database_unavailable(self, exc):
        now = time.monotonic()
        if self._offline_since is None:
            self._offline_since = now
            logger.warning(
                "SophiaDB became unavailable; reads use cached data and writes are queued "
                "in memory for up to %s seconds",
                _OFFLINE_CACHE_SECONDS,
            )
        self._last_recovery_error = exc
        self._next_recovery_attempt = now + _RECOVERY_INTERVAL_SECONDS

    def _flush_pending_writes(self):
        if not self._pending_writes:
            return
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                for document_key, payload in list(self._pending_writes.items()):
                    cursor.execute(
                        "INSERT INTO application_documents (document_key, payload) VALUES (%s, %s) "
                        "ON DUPLICATE KEY UPDATE payload = VALUES(payload)",
                        (document_key, payload),
                    )
                    self._pending_writes.pop(document_key, None)
        finally:
            connection.close()

    def _attempt_recovery(self, force=False):
        now = time.monotonic()
        if not force and now < self._next_recovery_attempt:
            return False
        self._next_recovery_attempt = now + _RECOVERY_INTERVAL_SECONDS

        try:
            if self._process is not None:
                self._stop_local_server()
                self._process = None
                self._ensure_local_server()
            else:
                connection = self._connect(include_database=False)
                connection.close()
            self._initialize_schema()
            self._flush_pending_writes()
        except (OSError, RuntimeError, pymysql.MySQLError) as exc:
            self._last_recovery_error = exc
            logger.warning("SophiaDB recovery attempt failed: %s", exc)
            return False

        self._offline_since = None
        self._next_recovery_attempt = 0.0
        self._last_recovery_error = None
        logger.info("SophiaDB connection recovered")
        return True

    def _run_database_operation(self, operation):
        if self._offline_since is not None:
            if self._attempt_recovery():
                try:
                    return operation()
                except Exception as exc:
                    if not self._is_connection_error(exc):
                        raise
                    self._mark_database_unavailable(exc)
                    raise SophiaDBUnavailableError(
                        "SophiaDB disconnected during recovery; cached data is available temporarily."
                    ) from exc
            else:
                elapsed = time.monotonic() - self._offline_since
                if elapsed >= _OFFLINE_CACHE_SECONDS:
                    raise SophiaDBUnavailableError(
                        "SophiaDB is still unavailable after the two-minute cache window; "
                        "database-backed operations have been stopped."
                    ) from self._last_recovery_error
                raise SophiaDBUnavailableError(
                    "SophiaDB is temporarily unavailable; using cached data."
                ) from self._last_recovery_error

        try:
            return operation()
        except Exception as exc:
            if not self._is_connection_error(exc):
                raise
            self._mark_database_unavailable(exc)
            if self._attempt_recovery(force=True):
                try:
                    result = operation()
                except Exception as retry_exc:
                    if not self._is_connection_error(retry_exc):
                        raise
                    self._mark_database_unavailable(retry_exc)
                    raise SophiaDBUnavailableError(
                        "SophiaDB recovery failed; cached data is available temporarily."
                    ) from retry_exc
                self._offline_since = None
                self._last_recovery_error = None
                return result
            raise SophiaDBUnavailableError(
                "SophiaDB recovery failed; cached data is available temporarily."
            ) from self._last_recovery_error

    def _load_cached_or_legacy(self, key, path, default, text=False):
        if key in self._document_cache:
            value = json.loads(self._document_cache[key])
            if text and not isinstance(value, str):
                raise TypeError(f"Stored text document {path} is not a string")
            return value.strip() if text else value

        legacy_store = JsonDocumentStore(self.base_path)
        value = (
            legacy_store.load_text(path, default)
            if text
            else legacy_store.load_json(path, default)
        )
        if os.path.exists(path):
            self._document_cache[key] = json.dumps(
                value, indent=4, default=str, ensure_ascii=False
            )
        return value

    def _absolute_path(self, path):
        return os.path.abspath(
            path if os.path.isabs(path) else os.path.join(self.base_path, path)
        )

    def _document_key(self, path):
        absolute_path = self._absolute_path(path)
        try:
            relative_path = os.path.relpath(absolute_path, self.base_path)
        except ValueError as exc:
            raise ValueError(f"Data document is outside the application directory: {path}") from exc
        if relative_path == os.pardir or relative_path.startswith(os.pardir + os.sep):
            raise ValueError(f"Data document is outside the application directory: {path}")
        return relative_path.replace(os.sep, "/")

    def load_json(self, path, default):
        path = self._absolute_path(path)
        key = self._document_key(path)
        try:
            row = self._run_database_operation(lambda: self._select_document(key))
        except SophiaDBUnavailableError:
            if (
                self._offline_since is not None
                and time.monotonic() - self._offline_since >= _OFFLINE_CACHE_SECONDS
            ):
                raise
            return self._load_cached_or_legacy(key, path, default)

        if row is not None:
            self._document_cache[key] = row[0]
            return json.loads(row[0])

        if not os.path.exists(path):
            return default

        try:
            from lib.security.encryption import EncryptionManager

            legacy_data = EncryptionManager(self.base_path).load_json_file(path)
        except Exception as exc:
            raise RuntimeError(f"Could not migrate legacy JSON document {path}: {exc}") from exc
        if legacy_data is None:
            return default
        self.save_json(path, legacy_data)
        return legacy_data

    def _select_document(self, key):
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT payload FROM application_documents WHERE document_key = %s",
                    (key,),
                )
                return cursor.fetchone()
        finally:
            connection.close()

    def save_json(self, path, data):
        path = self._absolute_path(path)
        key = self._document_key(path)
        payload = json.dumps(data, indent=4, default=str, ensure_ascii=False)
        try:
            self._run_database_operation(lambda: self._write_document(key, payload))
        except SophiaDBUnavailableError:
            if (
                self._offline_since is not None
                and time.monotonic() - self._offline_since >= _OFFLINE_CACHE_SECONDS
            ):
                raise
            self._document_cache[key] = payload
            self._pending_writes[key] = payload
            return
        self._document_cache[key] = payload
        self._pending_writes.pop(key, None)

    def _write_document(self, key, payload):
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO application_documents (document_key, payload) VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE payload = VALUES(payload)",
                    (key, payload),
                )
        finally:
            connection.close()

    def export_documents(self):
        def export():
            connection = self._connect()
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT document_key, payload FROM application_documents ORDER BY document_key"
                    )
                    return cursor.fetchall()
            finally:
                connection.close()

        return self._run_database_operation(export)

    def import_documents(self, documents):
        validated_documents = []
        for document in documents:
            if (
                not isinstance(document, (list, tuple))
                or len(document) != 2
                or not isinstance(document[0], str)
                or not isinstance(document[1], str)
            ):
                raise ValueError("Invalid SophiaDB document backup entry")
            json.loads(document[1])
            validated_documents.append((document[0], document[1]))

        def restore():
            connection = self._connect()
            try:
                with connection.cursor() as cursor:
                    for document_key, payload in validated_documents:
                        cursor.execute(
                            "INSERT INTO application_documents (document_key, payload) VALUES (%s, %s) "
                            "ON DUPLICATE KEY UPDATE payload = VALUES(payload)",
                            (document_key, payload),
                        )
            finally:
                connection.close()

        self._run_database_operation(restore)
        for document_key, payload in validated_documents:
            self._document_cache[document_key] = payload

    def load_text(self, path, default):
        path = self._absolute_path(path)
        key = self._document_key(path)
        try:
            row = self._run_database_operation(lambda: self._select_document(key))
        except SophiaDBUnavailableError:
            if (
                self._offline_since is not None
                and time.monotonic() - self._offline_since >= _OFFLINE_CACHE_SECONDS
            ):
                raise
            return self._load_cached_or_legacy(key, path, default, text=True)

        if row is not None:
            self._document_cache[key] = row[0]
            value = json.loads(row[0])
            if not isinstance(value, str):
                raise TypeError(f"Stored text document {path} is not a string")
            return value.strip()

        if not os.path.exists(path):
            return default
        with open(path, "r", encoding="utf-8") as file:
            value = file.read().strip()
        self.save_text(path, value)
        return value

    def save_text(self, path, value):
        self.save_json(path, value)


def configure_document_store(base_path, testing=False):
    global _store
    with _store_lock:
        if testing or _TEST_MODE:
            _store = JsonDocumentStore()
            return _store

        fallback_value = os.environ.get("SOPHIADB_FALLBACK_TO_JSON", "true").lower()
        if fallback_value not in {"1", "true", "yes", "on", "0", "false", "no", "off"}:
            raise ValueError(f"Invalid SOPHIADB_FALLBACK_TO_JSON value: {fallback_value!r}")
        fallback_enabled = fallback_value in {"1", "true", "yes", "on"}

        try:
            _store = SophiaDBDocumentStore(base_path)
        except (OSError, RuntimeError, pymysql.MySQLError) as exc:
            if not fallback_enabled:
                raise
            logger.warning(
                "SophiaDB is unavailable (%s); using file-based JSON storage instead. "
                "Data written in fallback mode will not be synchronized with SophiaDB.",
                exc,
            )
            _store = JsonDocumentStore(base_path)
        else:
            logger.info("Using SophiaDB for application document storage")
        return _store


def _get_document_store(path=None):
    global _store
    with _store_lock:
        if _store is None:
            if _TEST_MODE:
                _store = JsonDocumentStore()
            else:
                base_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
                return configure_document_store(base_path)
        return _store


def load_json_document(path, default=None):
    return _get_document_store(path).load_json(path, default)


def save_json_document(path, data):
    _get_document_store(path).save_json(path, data)


def load_text_document(path, default=""):
    return _get_document_store(path).load_text(path, default)


def save_text_document(path, value):
    _get_document_store(path).save_text(path, value)


def export_encrypted_documents():
    store = _get_document_store()
    if not isinstance(store, SophiaDBDocumentStore):
        return None

    from lib.security.encryption import EncryptionManager

    export_json = json.dumps(store.export_documents(), ensure_ascii=False)
    return EncryptionManager(store.base_path).encrypt_data(export_json)


def restore_encrypted_documents(encrypted_payload):
    store = _get_document_store()
    if not isinstance(store, SophiaDBDocumentStore):
        raise RuntimeError("SophiaDB must be configured before restoring documents")

    from lib.security.encryption import EncryptionManager

    decrypted_json = EncryptionManager(store.base_path).decrypt_data(encrypted_payload)
    documents = json.loads(decrypted_json)
    if not isinstance(documents, list):
        raise ValueError("Invalid SophiaDB document backup")
    store.import_documents(documents)
