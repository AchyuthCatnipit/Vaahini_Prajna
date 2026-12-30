"""Daily safe copy of the portal data (users, settings, notifications, audit log, histories)."""
import os
import sqlite3
import subprocess
from pathlib import Path

from shared import database

from ..config import ROOT
from ..db import engine

BACKUP_DIR = ROOT / "backups" / "portal"
KEEP = 14


def _postgres(target):
    """pg_dump runs inside the database container, so nothing has to be installed on this computer."""
    tmp = target.with_suffix(".tmp")
    with tmp.open("wb") as fh:
        done = subprocess.run(["docker", "exec", "vaahini-db", "pg_dump", "-U", "odoo", "-Fc", "-n", database.SCHEMA,
                               os.environ["ODOO_DB"]], stdout=fh, stderr=subprocess.PIPE, timeout=300)
    if done.returncode or not tmp.stat().st_size:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Backup failed: {done.stderr.decode(errors='replace').strip()[-300:]}")
    tmp.replace(target)


def _sqlite(target):
    src = Path(engine.url.database)
    if not src.is_absolute():
        src = (ROOT / src).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Portal database not found: {src}")
    # SQLite's backup API makes a consistent copy even while the portal is writing to it
    with sqlite3.connect(str(src)) as source, sqlite3.connect(str(target)) as dest:
        source.backup(dest)


def backup_portal_db():
    postgres = database.on_postgres()
    suffix = ".dump" if postgres else ".db"
    target = database.backup_name(BACKUP_DIR, "portal", suffix)
    (_postgres if postgres else _sqlite)(target)
    for f in sorted(BACKUP_DIR.glob(f"portal-*{suffix}"))[:-KEEP]:
        f.unlink(missing_ok=True)
    return f"Portal database backed up ({target.stat().st_size // 1024} KB) - keeping the last {KEEP} copies"
