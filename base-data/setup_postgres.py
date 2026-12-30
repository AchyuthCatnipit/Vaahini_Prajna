"""Move the portal's own data from SQLite and JSON files into PostgreSQL (Odoo's database, own schema "portal").

  python base-data\\setup_postgres.py          makes the change once (stop the portal first)
  python base-data\\setup_postgres.py --check  shows what is stored in PostgreSQL, changes nothing

The old files are only read and stay where they are. Odoo's own tables are not changed.
To go back to them, remove the VAAHINI_DB_URL line from .env.
"""
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shared import database  # noqa: E402

DB_CONTAINER, PORT_CONTAINER = "vaahini-db", "vaahini-db-port"
ROLE, SCHEMA = "vaahini_portal", database.SCHEMA
SQLITE = ROOT / "portal" / "backend" / "portal.db"
LOGS, PO, GRN = ROOT / "logs", ROOT / "vaahini-po" / "output", ROOT / "vaahini-grn" / "output"
HISTORIES = [LOGS / f"{n}.jsonl" for n in ("bot_runs", "trigger_runs", "portal_actions", "approval_details",
                                           "purchase_requests", "challan_uploads")]
DOCUMENTS = [LOGS / "trigger_state.json", LOGS / "uc1_level1.json", PO / "requirements.json", GRN / "challan_registry.json"]
WORKFLOWS = [PO / "uc1_workflow.db", GRN / "uc2_workflow.db"]


def stop(text):
    raise SystemExit(f"\nSTOPPED: {text}")


def docker(*args, **kw):
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    except FileNotFoundError:
        stop("Docker was not found. Start Docker Desktop first.")


def in_use(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def psql(sql, *options):
    done = docker("exec", "-i", DB_CONTAINER, "psql", "-U", "odoo", "-d", os.environ["ODOO_DB"], "-v", "ON_ERROR_STOP=1",
                  "-qAt", *options, input=sql)
    if done.returncode:
        stop(f"PostgreSQL refused: {done.stderr.strip()[-400:]}")
    return done.stdout.strip()


# ---------------------------------------------------------------- steps
def check_before_start():
    if database.on_postgres():
        stop("VAAHINI_DB_URL is already in .env, so the change was made before. Use --check to look at the data.")
    if in_use(8000):
        stop("The portal backend is still running. Stop it with Ctrl + C, then run this again.")
    if not SQLITE.exists():
        stop(f"{SQLITE} was not found.")
    if docker("exec", DB_CONTAINER, "pg_isready", "-U", "odoo").returncode:
        stop("The database container is not running. Start it: cd D:\\VAAHINI, then: docker compose up -d")
    done = psql(f"SELECT to_regclass('{SCHEMA}.documents') IS NOT NULL")
    if done == "t" and psql(f"SELECT count(*) FROM {SCHEMA}.documents WHERE name = 'setup_done'") != "0":
        stop(f'The schema "{SCHEMA}" already holds portal data, but .env does not point to it. Nothing was changed.')
    print("1. Checks: OK")


def back_up_odoo():
    folder = ROOT / "backups" / "before_postgres"
    target = database.backup_name(folder, "vaahini", ".dump")
    with target.open("wb") as fh:
        done = subprocess.run(["docker", "exec", DB_CONTAINER, "pg_dump", "-U", "odoo", "-Fc", os.environ["ODOO_DB"]],
                              stdout=fh, stderr=subprocess.PIPE)
    if done.returncode or target.stat().st_size < 1000:
        stop(f"The backup failed: {done.stderr.decode(errors='replace').strip()[-300:]}")
    print(f"2. Backup of the Odoo database: {target.relative_to(ROOT)} ({target.stat().st_size / 1e6:.1f} MB)")


def open_port():
    """The database has no port on this computer. A small helper container gives it one, for this computer only,
    so D:\\VAAHINI\\docker-compose.yml does not have to change."""
    mapped = docker("port", PORT_CONTAINER, "5432/tcp")
    if mapped.returncode and docker("inspect", PORT_CONTAINER).returncode == 0:
        docker("start", PORT_CONTAINER)
        mapped = docker("port", PORT_CONTAINER, "5432/tcp")
    if mapped.returncode == 0 and mapped.stdout.strip():
        port = int(mapped.stdout.split(":")[-1])
    else:
        networks = json.loads(docker("inspect", DB_CONTAINER, "--format", "{{json .NetworkSettings.Networks}}").stdout)
        port = next((p for p in (5433, 5434, 5435, 5436) if not in_use(p)), None) or stop("Ports 5433 to 5436 are all in use.")
        done = docker("run", "-d", "--name", PORT_CONTAINER, "--restart", "unless-stopped", "--network", next(iter(networks)),
                      "-p", f"127.0.0.1:{port}:5432", "alpine/socat", "TCP-LISTEN:5432,fork,reuseaddr",
                      f"TCP:{DB_CONTAINER}:5432")
        if done.returncode:
            docker("rm", "-f", PORT_CONTAINER)
            stop(f"The helper container could not start: {done.stderr.strip()[-300:]}")
    print(f"3. Database port on this computer: {port}")
    return port


def create_schema(port):
    """A database user that can only use its own schema: it cannot read or change Odoo's tables."""
    password = secrets.token_urlsafe(24)
    if psql(f"SELECT count(*) FROM pg_namespace WHERE nspname = '{SCHEMA}'") != "0":     # left over from a run that stopped
        psql(f"ALTER SCHEMA {SCHEMA} RENAME TO {SCHEMA}_unfinished_{datetime.now():%Y%m%d_%H%M%S}")
    psql(f"""
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') THEN CREATE ROLE {ROLE}; END IF;
END $$;
ALTER ROLE {ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{password}';
CREATE SCHEMA {SCHEMA} AUTHORIZATION {ROLE};
""")
    os.environ["VAAHINI_DB_URL"] = f"postgresql://{ROLE}:{password}@127.0.0.1:{port}/{os.environ['ODOO_DB']}"
    for attempt in range(10):
        try:
            database.engine()
            break
        except RuntimeError as e:
            if attempt == 9:
                stop(str(e))
            time.sleep(1)
    print(f'4. Schema "{SCHEMA}" and database user "{ROLE}": created')


def _portal_tables():
    from portal.backend import models  # noqa: F401
    from portal.backend.db import Base, engine
    from portal.backend.services import notifications, settings_store  # noqa: F401
    Base.metadata.create_all(engine)
    return Base.metadata.sorted_tables, engine


def _read_sqlite():
    """{table: rows} exactly as the portal reads them, so dates and yes/no values keep their type."""
    from sqlalchemy import create_engine, inspect, select
    tables, _ = _portal_tables()
    source = create_engine(f"sqlite:///{SQLITE}")
    here = {t: {c["name"] for c in inspect(source).get_columns(t)} for t in inspect(source).get_table_names()}
    unknown = set(here) - {t.name for t in tables} - {"sqlite_sequence"}
    if unknown:
        stop(f"portal.db has tables this program does not know: {', '.join(sorted(unknown))}")
    out = {}
    with source.connect() as db:
        for t in tables:
            columns = [c for c in t.columns if c.name in here.get(t.name, ())]
            rows = [dict(r) for r in db.execute(select(*columns)).mappings()] if columns else []
            for r in rows:
                for c in t.columns:       # columns that were added later can be empty in old rows
                    if r.get(c.name) is None and not c.nullable and c.default is not None and c.default.is_scalar:
                        r[c.name] = c.default.arg
            out[t] = rows
    source.dispose()
    return out


def copy_data():
    from sqlalchemy import func, select, text
    tables = _read_sqlite()
    counts = {}
    with database.engine().begin() as db:      # everything or nothing
        for t, rows in tables.items():
            if rows:
                db.execute(t.insert(), rows)
            if "id" in t.c:
                db.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "
                                f"(SELECT coalesce(max(id), 0) + 1 FROM {t.name}), false)"))
            counts[t.name] = (len(rows), db.scalar(select(func.count()).select_from(t)))
        for path in HISTORIES:
            good, bad = [], 0
            for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else ():
                try:
                    good.append(json.loads(line))
                except ValueError:
                    bad += bool(line.strip())
            if good:
                db.execute(text("INSERT INTO event_log (stream, entry) VALUES (:s, CAST(:e AS json))"),
                           [{"s": database._name(path), "e": json.dumps(x)} for x in good])
            n = db.scalar(text("SELECT count(*) FROM event_log WHERE stream = :s"), {"s": database._name(path)})
            counts[path.stem + (f" ({bad} unreadable line(s) left out)" if bad else "")] = (len(good), n)
        files = [p for p in DOCUMENTS if p.exists()] + sorted((PO / "analysis").glob("*.json"))
        for path in files:
            db.execute(text("INSERT INTO documents (name, data) VALUES (:n, CAST(:d AS json))"),
                       {"n": database._name(path), "d": json.dumps(json.loads(path.read_text(encoding="utf-8")))})
        counts["documents (comparisons, requirements, challans)"] = (len(files), db.scalar(text("SELECT count(*) FROM documents")))
    print("5. Data copied (old -> PostgreSQL):")
    for name, (a, b) in counts.items():
        print(f"     {name}: {a} -> {b}")
    if any(a != b for a, b in counts.values()):
        stop("The numbers do not match. .env was not changed, so the portal still uses the old files.")


def copy_workflows():
    """Paused and finished approvals, step by step, through LangGraph's own interface."""
    from langgraph.checkpoint.sqlite import SqliteSaver
    target = database.checkpointer(None)
    total = 0
    for path in WORKFLOWS:
        if not path.exists():
            continue
        with tempfile.TemporaryDirectory() as folder:      # LangGraph would write to the old file, so it gets a copy
            for f in path.parent.glob(path.name + "*"):
                shutil.copy(f, folder)
            source = SqliteSaver(sqlite3.connect(str(Path(folder) / path.name), check_same_thread=False))
            steps = sorted(source.list(None), key=lambda s: s.checkpoint["id"])
            source.conn.close()
        for s in steps:
            conf = s.config["configurable"]
            before = s.parent_config or {"configurable": {"thread_id": conf["thread_id"], "checkpoint_ns": conf["checkpoint_ns"]}}
            saved = target.put(before, s.checkpoint, s.metadata, s.checkpoint["channel_versions"])
            by_task = {}
            for task, channel, value in s.pending_writes or []:
                by_task.setdefault(task, []).append((channel, value))
            for task, writes in by_task.items():
                target.put_writes(saved, writes, task)
        total += len(steps)
    found = sum(1 for _ in target.list(None))
    target.conn.close()
    print(f"6. Approval workflow steps: {total} -> {found}")
    if total != found:
        stop("The numbers do not match. .env was not changed, so the portal still uses the old files.")


def switch_on():
    database.save(Path("setup_done.json"), {"at": datetime.now().isoformat(timespec="seconds"), "from": str(ROOT)})
    env = ROOT / ".env"
    data = env.read_bytes()
    line = f"VAAHINI_DB_URL={os.environ['VAAHINI_DB_URL']}".encode()
    env.write_bytes(data + (b"" if data.endswith(b"\n") or not data else b"\r\n") + line + b"\r\n")
    print("7. .env: the portal and the bots now use PostgreSQL")


def show():
    from sqlalchemy import text
    if not database.on_postgres():
        stop("VAAHINI_DB_URL is not in .env: the portal still uses SQLite and JSON files.")
    with database.engine().connect() as db:
        version = db.scalar(text("SHOW server_version")).split()[0]
        print(f"\nPostgreSQL {version}, database {db.scalar(text('SELECT current_database()'))}, schema {SCHEMA}, "
              f"user {db.scalar(text('SELECT current_user'))}")
        for name in db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = :s ORDER BY 1"), {"s": SCHEMA}).all():
            print(f"  {name}: {db.scalar(text(f'SELECT count(*) FROM {name}'))} rows")
        odoo = db.scalar(text("SELECT has_table_privilege(current_user, 'public.res_users', 'SELECT')"))
        print(f"  Can this user read Odoo's tables directly: {'YES - please tell Claude' if odoo else 'no (as intended)'}")


if __name__ == "__main__":
    if "--check" not in sys.argv:
        check_before_start()
        back_up_odoo()
        create_schema(open_port())
        copy_data()
        copy_workflows()
        switch_on()
    show()
