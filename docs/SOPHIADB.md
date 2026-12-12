# SophiaDB storage

Structured application records are stored in SophiaDB's MySQL-compatible interface, in the `application_documents` table. Existing JSON documents are imported on first access; their source files are left in place as migration copies. New writes go to SophiaDB. Uploaded media, generated site files, Git repositories, and Identitas authentication remain file- or SQLite-backed.

## Local Windows server

The Windows app starts `vendor/SophiaDB/sophiaDB-windows-amd64.exe` automatically when nothing is listening on `127.0.0.1:3306`. The bundled server listens on port 3306 only. The database file and key are stored at `data/sophiadb.db` and `data/sophiadb.key`. `data/.sophiadb_auth_key` is used to derive a strong local app password; the temporary MySQL auth JSON is deleted after startup.

On platforms without the bundled Windows executable, or if SophiaDB cannot be reached during startup, the app defaults to the original JSON-file store and logs a warning. Set `SOPHIADB_FALLBACK_TO_JSON=false` to require SophiaDB and fail startup instead. Fallback is selected at startup only: the app does not switch storage backends during a running process, avoiding silent split or stale data if a server later disconnects. When using the fallback, application documents continue to be saved to their legacy JSON/text paths.

## Runtime recovery

When an established SophiaDB connection fails, the app attempts immediate recovery and retries no more frequently than every five seconds. For a locally managed server it restarts the server process; for a managed server it retries the connection. During an outage, reads use the in-memory document cache (or the legacy file for documents not yet cached), and writes are queued in memory. Queued writes are flushed when SophiaDB returns.

After two minutes without recovery, database-backed operations fail with HTTP 503 rather than silently continuing against stale data. Recovery attempts continue on later requests. Cached writes are held in memory only, so a process crash during an outage can lose writes that have not yet been flushed. Run a persistent SophiaDB server for deployments that need durable writes through host or process failures.

The bundled executable listens on all interfaces at port 3306 and does not document a bind-address or TLS option. Local auto-start therefore exposes an authenticated, non-TLS MySQL listener to the network. The app generates a high-entropy password by default. Keep the data directory private and restrict port 3306 at the host firewall. This listener behavior is inherent to the bundled executable.

Set `SOPHIADB_AUTO_START=false` to require an already-running server. Set `SOPHIADB_HOST`, `SOPHIADB_PORT`, `SOPHIADB_DATABASE`, `SOPHIADB_USER`, and `SOPHIADB_PASSWORD` to connect to a managed server. The bundled executable is Windows-only; Linux/Docker can use a managed server or the JSON fallback described above.

The built-in backup includes a logical snapshot of SophiaDB documents encrypted with the app's Fernet key. Keep `data/.encryption_key` separately and securely; the encrypted snapshot cannot be read or restored without it. The snapshot is taken through a database query, so it does not copy a live bbolt file.

To restore the `sophiadb/documents.json.fernet` member from a backup, start the app against the destination SophiaDB and pass that member's bytes to `restore_encrypted_documents()`:

```python
from zipfile import ZipFile
from lib.data.sophia_db import restore_encrypted_documents

with ZipFile("backup.zip") as backup:
    restore_encrypted_documents(backup.read("sophiadb/documents.json.fernet"))
```

This imports or replaces the exported document keys.

For manual file-level backups instead, stop the app and copy `data/sophiadb.db`, `data/sophiadb.key`, and `data/.sophiadb_auth_key` together. Do not copy the master key separately from its database.
