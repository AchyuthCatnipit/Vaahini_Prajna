"""Portal side of 'Enter quotation by hand' (Quotation Analysis page)."""
import sys

from ..config import ROOT
from . import approvals, scheduler
from .odoo_data import odoo

PO_DIR = str(ROOT / "vaahini-po")
if PO_DIR not in sys.path:
    sys.path.insert(0, PO_DIR)
import open_rfqs  # noqa: E402


class BotBusy(Exception):
    """The quotations bot is working right now."""


def list_unread():
    return [{k: v for k, v in x.items() if k != "origin"} for x in open_rfqs.list_unread(odoo())]


def document(rfq, name):
    """Path of a file the vendor sent, only when it really is in that RFQ's folder."""
    return next((f for f in open_rfqs.document_files(rfq) if f.name == name), None)


def save(rfq, data, person, source):
    lock = scheduler.job_lock("uc1_quotes")
    if not lock.acquire(blocking=False):     # the bot writes the same file
        raise BotBusy("The bot is reading or comparing quotations right now. Please try again in a minute.")
    try:
        quote = open_rfqs.save_manual_quote(odoo(), rfq, data, person, source)
    finally:
        lock.release()
    try:
        waiting = approvals.is_pending("uc1")
    except Exception:          # the quotation is saved; the trigger checks this again itself
        waiting = False
    if not waiting:
        scheduler.run_now("uc1_quotes")      # compares as soon as all vendors have answered
    return {"checks": quote["checks"], "approval_waiting": bool(waiting)}
