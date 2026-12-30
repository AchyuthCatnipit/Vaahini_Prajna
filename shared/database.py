"""Where the portal and the bots keep their own data (users, audit log, histories, comparisons, workflow state).

With VAAHINI_DB_URL in .env everything is in PostgreSQL: the same database as Odoo, in its own schema "portal".
Without it, the older SQLite and JSON files are used. base-data\\setup_postgres.py makes the change.
Business data (vendors, RFQs, POs, stock) is never touched from here: that goes through Odoo.
"""
import json
import os
import sqlite3
import sys
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

SCHEMA = "portal"
HELP = ("PostgreSQL cannot be reached. Start Docker from D:\\VAAHINI (docker compose up -d) and check that the containers "
        "vaahini-db and vaahini-db-port are running (docker ps)")
_OPTIONS = f"-csearch_path={SCHEMA}"
_TABLES = """
CREATE TABLE IF NOT EXISTS event_log (
    id bigserial PRIMARY KEY, stream text NOT NULL, saved_at timestamptz NOT NULL DEFAULT now(), entry json NOT NULL);
CREATE INDEX IF NOT EXISTS event_log_stream ON event_log (stream, id);
CREATE TABLE IF NOT EXISTS documents (
    name text PRIMARY KEY, saved_at timestamptz NOT NULL DEFAULT now(), data json NOT NULL);
"""


def url():
    return os.getenv("VAAHINI_DB_URL", "").strip()


def on_postgres():
    return bool(url())


@lru_cache(maxsize=1)
def engine():
    """SQLAlchemy engine for PostgreSQL, with the two tables of this module."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import OperationalError
    eng = create_engine(url().replace("postgresql://", "postgresql+psycopg://", 1), pool_pre_ping=True,
                        connect_args={"options": _OPTIONS, "connect_timeout": 5})
    try:
        with eng.begin() as db:
            if not db.scalar(text("SELECT to_regclass('documents')")) or not db.scalar(text("SELECT to_regclass('event_log')")):
                for statement in filter(str.strip, _TABLES.split(";")):
                    db.execute(text(statement))
    except OperationalError as e:
        raise RuntimeError(f"{HELP}. Details: {str(e.orig).strip().splitlines()[0]}") from None
    return eng


def _name(path):
    """Name in the database for what used to be this file: logs/bot_runs.jsonl -> bot_runs."""
    path = Path(path)
    return f"analysis/{path.stem}" if path.parent.name == "analysis" else path.stem


# ---------------------------------------------------------------- histories: one entry per line
def _append_file(path, entry):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def append(path, entry):
    """Add one entry to a history. What it describes has already happened, so a database problem must not stop the
    caller: the entry then goes to logs/not_saved_<name>.jsonl."""
    path = Path(path)
    if not on_postgres():
        return _append_file(path, entry)
    from sqlalchemy import text
    try:
        with engine().begin() as db:
            db.execute(text("INSERT INTO event_log (stream, entry) VALUES (:s, CAST(:e AS json))"),
                       {"s": _name(path), "e": json.dumps(entry)})
    except Exception as e:
        _append_file(ROOT / "logs" / f"not_saved_{path.stem}.jsonl", entry)
        print(f"  (history entry for {path.stem} was written to logs, not to the database: {e})", file=sys.stderr)


def entries(path, limit=None):
    """All entries, oldest first, or only the last `limit`."""
    path = Path(path)
    if on_postgres():
        from sqlalchemy import text
        with engine().connect() as db:
            rows = db.execute(text("SELECT entry FROM event_log WHERE stream = :s ORDER BY id DESC"
                                   + (" LIMIT :n" if limit else "")),
                              {"s": _name(path), **({"n": limit} if limit else {})}).scalars().all()
        return rows[::-1]
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out[-limit:] if limit else out


# ---------------------------------------------------------------- documents: one JSON value that is replaced
def load(path, default=None):
    path = Path(path)
    if on_postgres():
        from sqlalchemy import text
        with engine().connect() as db:
            row = db.execute(text("SELECT data FROM documents WHERE name = :n"), {"n": _name(path)}).first()
        return row[0] if row else default
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path, data):
    path = Path(path)
    if on_postgres():
        from sqlalchemy import text
        with engine().begin() as db:
            db.execute(text("INSERT INTO documents (name, data) VALUES (:n, CAST(:d AS json)) "
                            "ON CONFLICT (name) DO UPDATE SET data = excluded.data, saved_at = now()"),
                       {"n": _name(path), "d": json.dumps(data)})
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def load_folder(folder):
    """{name: data} of every document that belongs in this folder."""
    folder = Path(folder)
    if on_postgres():
        from sqlalchemy import text
        with engine().connect() as db:
            rows = db.execute(text("SELECT name, data FROM documents WHERE name LIKE :p"), {"p": f"{folder.name}/%"}).all()
        return {name.split("/", 1)[1]: data for name, data in rows}
    out = {}
    for p in folder.glob("*.json") if folder.is_dir() else ():
        try:
            out[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return out


# ---------------------------------------------------------------- LangGraph: state of paused approvals
def checkpointer(sqlite_file):
    """Saver for the approval workflows. Close it with saver.conn.close()."""
    if not on_postgres():
        from langgraph.checkpoint.sqlite import SqliteSaver
        return SqliteSaver(sqlite3.connect(str(sqlite_file), check_same_thread=False))
    import psycopg
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    try:
        conn = psycopg.connect(url(), autocommit=True, prepare_threshold=0, row_factory=dict_row, options=_OPTIONS,
                               connect_timeout=5)
    except psycopg.OperationalError as e:
        raise RuntimeError(f"{HELP}. Details: {str(e).strip().splitlines()[0]}") from None
    saver = PostgresSaver(conn)
    if not conn.execute("SELECT to_regclass('checkpoint_migrations') AS t").fetchone()["t"]:
        saver.setup()
    return saver


def backup_name(folder, stem, suffix):
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{stem}-{datetime.now():%Y%m%d-%H%M}{suffix}"
