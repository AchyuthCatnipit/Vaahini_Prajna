"""Keeps every supplier comparison for the Quotation Analysis page in the portal."""
import json
import re
from datetime import datetime
from pathlib import Path

from shared import database

OUT = Path(__file__).resolve().parent / "output"
FOLDER = OUT / "analysis"
WORKFLOW_RE = re.compile(r"^uc1-\d{8}-\d{6}$")


def _file(workflow):
    if not WORKFLOW_RE.match(str(workflow or "")):
        raise ValueError("Not a valid workflow id")
    return FOLDER / f"{workflow}.json"


def _write(workflow, data):
    database.save(_file(workflow), data)


def load(workflow):
    try:
        return database.load(_file(workflow))
    except (OSError, ValueError):
        return None


def save_current(origin=""):
    """Copy the comparison that was just made. Returns the workflow id."""
    workflow = (OUT / "uc1_current_thread.txt").read_text(encoding="utf-8").strip()
    data = json.loads((OUT / "supplier_comparison.json").read_text(encoding="utf-8"))
    made = datetime.strptime(workflow[4:], "%Y%m%d-%H%M%S").isoformat(timespec="seconds")
    _write(workflow, {"workflow": workflow, "origin": origin or "", "created": made, "decision": None, **data})
    return workflow


def save_decision(decision):
    """decision: {"decision", "by", "at", "comment"} for the current workflow."""
    workflow = (OUT / "uc1_current_thread.txt").read_text(encoding="utf-8").strip()
    data = load(workflow)
    if data:
        _write(workflow, {**data, "decision": decision})


def list_all():
    """Newest first."""
    items = database.load_folder(FOLDER)
    return [items[name] for name in sorted(items, reverse=True) if WORKFLOW_RE.match(name) and items[name]]
