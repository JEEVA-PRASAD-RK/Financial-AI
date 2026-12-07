"""Encrypted database backups for Finace.

    python scripts/backup_db.py --new-key          print a fresh FIN_AI_BACKUP_KEY
    python scripts/backup_db.py                    dump, compress, encrypt into backups/
    python scripts/backup_db.py --decrypt FILE OUT turn a backup back into a .sql file

Backups are compressed with gzip and encrypted with FIN_AI_BACKUP_KEY (a
Fernet key, separate from the app's keys), so a copied backup file is useless
without the key. Keep the key somewhere other than the server: a password
manager or your cloud provider's secret store. Only the newest
FIN_AI_BACKUP_KEEP files (default 14) are kept.

Run it daily, e.g. with Windows Task Scheduler or cron, and copy the files
to another machine or storage bucket. Test a restore now and then:
    python scripts/backup_db.py --decrypt backups/<file>.enc restore.sql
    mysql -u root -p finance_ai < restore.sql
"""
from __future__ import annotations

import argparse
import gzip
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cryptography.fernet import Fernet, InvalidToken  # noqa: E402

from backend.config import get_database_config  # noqa: E402  (also loads backend/.env)


def _key() -> Fernet:
    key = os.getenv("FIN_AI_BACKUP_KEY", "").strip()
    if not key:
        sys.exit("Set FIN_AI_BACKUP_KEY first (create one with: python scripts/backup_db.py --new-key).")
    try:
        return Fernet(key.encode())
    except ValueError:
        sys.exit("FIN_AI_BACKUP_KEY is not a valid key. Create one with --new-key.")


def backup() -> Path:
    fernet = _key()
    cfg = get_database_config()
    dump = os.getenv("FIN_AI_MYSQLDUMP", "").strip() or shutil.which("mysqldump")
    if not dump:
        sys.exit("mysqldump was not found. Install the MySQL client tools or set FIN_AI_MYSQLDUMP to its full path.")
    args = [dump, "--single-transaction", "--routines", "--no-tablespaces", "--default-character-set=utf8mb4",
            "-h", cfg["host"], "-u", cfg["user"], cfg["database"]]
    if cfg.get("ssl_ca"):
        args[1:1] = ["--ssl-ca", cfg["ssl_ca"], "--ssl-mode=VERIFY_IDENTITY"]
    # The password goes in the environment, not the command line (which other users can see).
    env = {**os.environ, "MYSQL_PWD": cfg["password"]}
    result = subprocess.run(args, capture_output=True, env=env, check=False)
    if result.returncode != 0:
        sys.exit("mysqldump failed: " + result.stderr.decode(errors="replace").strip()[:500])
    sealed = fernet.encrypt(gzip.compress(result.stdout, compresslevel=9))
    folder = Path(os.getenv("FIN_AI_BACKUP_DIR", "").strip() or ROOT / "backups")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"finace-{datetime.now():%Y%m%d-%H%M%S}.sql.gz.enc"
    target.write_bytes(sealed)
    keep = max(1, int(os.getenv("FIN_AI_BACKUP_KEEP", "14") or 14))
    for old in sorted(folder.glob("finace-*.sql.gz.enc"))[:-keep]:
        old.unlink()
    print(f"Backup written: {target} ({len(sealed) / 1024:.0f} KB)")
    return target


def decrypt(source: str, out: str) -> None:
    try:
        data = gzip.decompress(_key().decrypt(Path(source).read_bytes()))
    except InvalidToken:
        sys.exit("This backup can't be opened with the current FIN_AI_BACKUP_KEY.")
    Path(out).write_bytes(data)
    print(f"Decrypted to {out}. It holds everyone's data: delete it once restored.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--new-key", action="store_true", help="print a new FIN_AI_BACKUP_KEY")
    parser.add_argument("--decrypt", nargs=2, metavar=("BACKUP", "OUT_SQL"), help="decrypt a backup to a .sql file")
    args = parser.parse_args()
    if args.new_key:
        print(Fernet.generate_key().decode())
    elif args.decrypt:
        decrypt(*args.decrypt)
    else:
        backup()


if __name__ == "__main__":
    main()
