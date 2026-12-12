# Data encryption

## SophiaDB

Application records and settings are stored in SophiaDB. The database uses `data/sophiadb.key`; keep it with `data/sophiadb.db`, since the key may be required to open the database. The local app password is derived from `data/.sophiadb_auth_key`, which must also be kept private.

The built-in backup stores a logical SophiaDB snapshot encrypted with the Fernet key at `data/.encryption_key`. Back up that key separately and securely. To restore the snapshot, first start the app against the destination SophiaDB, then call:

```python
from zipfile import ZipFile
from lib.data.sophia_db import restore_encrypted_documents

with ZipFile("backup.zip") as backup:
    restore_encrypted_documents(backup.read("sophiadb/documents.json.fernet"))
```

For manual file-level backups, stop the app and copy `data/sophiadb.db`, `data/sophiadb.key`, and `data/.sophiadb_auth_key` together. See [SophiaDB storage](SOPHIADB.md) for deployment details.

## Legacy file encryption

The Fernet file-encryption utility remains for legacy JSON files and files explicitly managed by the encryption panel. Legacy app records are imported into SophiaDB when first read; their old files remain as migration copies and are no longer updated. Enabling or disabling Fernet encryption does not enable or disable SophiaDB storage protection.

The Fernet key is `data/.encryption_key`. The `data/.encryption_enabled` flag controls encryption of legacy files; encryption is not enabled unless this flag exists. The key is generated on startup if it is missing.

```python
from lib.security.encrypted_files import load_encrypted_json, save_encrypted_json

value = load_encrypted_json("data/legacy.json")
save_encrypted_json("data/legacy.json", value)
```

### Admin panel and CLI

The admin settings page and `encrypt_config.py` manage Fernet encryption for legacy files:

```powershell
python encrypt_config.py status
python encrypt_config.py enable
python encrypt_config.py disable
python encrypt_config.py backup
python encrypt_config.py restore <key>
```

The CLI key backup and rotation commands affect only the Fernet key, not `data/sophiadb.key`. SophiaDB key rotation is not managed by these commands.

## Security notes

- Keep all keys out of version control and store backups in a restricted location.
- Restrict access to `data/.encryption_key`, `data/sophiadb.key`, and `data/.sophiadb_auth_key`.
- Uploaded files, generated site files, and application source are not encrypted by these mechanisms.
- SophiaDB's bundled Windows server listens on all interfaces without TLS; restrict port 3306 with the host firewall.
