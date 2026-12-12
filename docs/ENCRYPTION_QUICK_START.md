# Data encryption quick start

Structured application data is stored in SophiaDB. Keep `data/sophiadb.db`, `data/sophiadb.key`, and `data/.sophiadb_auth_key` private. See [SophiaDB storage](SOPHIADB.md) for local startup, migration, backups, and network exposure.

The Fernet utility is retained for legacy JSON files. It generates `data/.encryption_key` on startup, but Fernet file encryption is enabled only when `data/.encryption_enabled` exists. Enabling or disabling Fernet encryption does not alter SophiaDB storage.

```powershell
python encrypt_config.py status
python encrypt_config.py enable
python encrypt_config.py backup
```

The built-in backup includes an encrypted logical SophiaDB snapshot. Keep `data/.encryption_key` separately to restore that snapshot; use `restore_encrypted_documents()` as shown in [the encryption guide](ENCRYPTION.md).
