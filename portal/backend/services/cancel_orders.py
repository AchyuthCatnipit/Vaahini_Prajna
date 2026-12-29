"""Cancel an RFQ or a purchase order from the portal, so nobody has to open Odoo for it."""
import html
import json
import re
from contextlib import contextmanager

from ..config import ROOT
from . import approvals, scheduler
from .odoo_data import odoo

PO_JOB = ROOT / "vaahini-po" / "output" / "po_update_request.json"
RFQ_STATES, PO_STATES = ("draft", "sent"), ("purchase", "to approve")


class NotAllowed(Exception):
    """This order cannot be cancelled now; the text says why."""


@contextmanager
def _bots_paused():
    """No bot and no approval may work on orders while one is being cancelled."""
    held = []
    try:
        for lock in (approvals.decision_lock(), scheduler.job_lock("uc1_quotes"), scheduler.job_lock("uc2_challans")):
            if not lock.acquire(blocking=False):
                raise NotAllowed("A bot or an approval is working on orders right now. Please try again in a minute.")
            held.append(lock)
        yield
    finally:
        for lock in held:
            lock.release()


def _mentions(text, name):
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text or "") is not None


def _why_not(po, lines):
    """Reason why this order must not be cancelled, or ''."""
    name = po["name"]
    if po["state"] == "cancel":
        return f"{name} is already cancelled"
    if po["state"] not in RFQ_STATES + PO_STATES:
        return f"{name} is closed and cannot be cancelled"
    if any((l["qty_received"] or 0) > 0 for l in lines):
        return f"Goods were already received for {name}, so it cannot be cancelled"
    if any((l["qty_invoiced"] or 0) > 0 for l in lines):
        return f"A vendor bill exists for {name}, so it cannot be cancelled"
    for item in approvals.pending_list(force=True):
        if item["pending"] and _mentions(item["details"], name):
            return f"{name} is part of an approval that is waiting. Approve or reject that first"
    try:
        job = json.loads(PO_JOB.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        job = {}
    if job.get("failed") and name in job.get("all_rfqs", []):
        return f"{name} was approved and the bot is still updating it in the ERP"
    return ""


def _tell_vendor(o, po):
    email = o.read("res.partner", [po["partner_id"][0]], ["email"])[0]["email"]
    if not email:
        return "The vendor has no email address, please inform them yourself."
    try:
        o.call("purchase.order", "message_post", [po["id"]],
               body=(f"<p>Dear {html.escape(po['partner_id'][1])},</p><p>We have cancelled our order <b>{po['name']}</b>. "
                     f"Please do not dispatch any goods against it.</p><p>If the goods were already sent, please contact us "
                     f"immediately.</p><p>Regards,<br/>Purchase Team, VAAHINI Pvt Ltd</p>"),
               subject=f"Cancelled: PO {po['name']}", partner_ids=[po["partner_id"][0]],
               message_type="comment", subtype_xmlid="mail.mt_comment")
        return f"The vendor was informed at {email}."
    except Exception:
        return "The email to the vendor failed, please inform them yourself."


def cancel(po_id, reason, person, inform_vendor, may_cancel_po):
    """Returns {"reference", "was_po", "message"}. Raises NotAllowed or PermissionError."""
    o = odoo()
    with _bots_paused():
        found = o.search_read("purchase.order", [["id", "=", po_id]], ["id", "name", "state", "partner_id"], limit=1)
        if not found:
            raise NotAllowed("Order not found")
        po = found[0]
        was_po = po["state"] in PO_STATES
        if was_po and not may_cancel_po:
            raise PermissionError("Only the Procurement Manager can cancel a confirmed purchase order")
        lines = o.search_read("purchase.order.line", [["order_id", "=", po_id]], ["qty_received", "qty_invoiced"])
        why = _why_not(po, lines)
        if why:
            raise NotAllowed(why)
        try:
            o.call("purchase.order", "button_cancel", [po_id])
        except Exception as e:
            raise NotAllowed(f"The ERP did not allow it: {e}") from None
        if o.read("purchase.order", [po_id], ["state"])[0]["state"] != "cancel":
            raise NotAllowed("The ERP did not cancel the order, please check it")

        # From here on the order IS cancelled: a problem below is reported, never raised
        message = ""
        kind = "Purchase Order cancelled" if was_po else "RFQ cancelled"
        try:
            o.call("purchase.order", "message_post", [po_id],
                   body=f"<p><b>{kind}</b> by {html.escape(person)} in the VAAHINI portal.</p><p>Reason: {html.escape(reason)}</p>",
                   message_type="comment", subtype_xmlid="mail.mt_note")
            for a in o.search_read("mail.activity", [["res_model", "=", "purchase.order"], ["res_id", "=", po_id]], ["id"]):
                o.call("mail.activity", "action_feedback", [a["id"]], feedback=f"{kind}: {reason}")
        except Exception:
            message = "The note in the order history could not be saved. "
        if was_po and inform_vendor:
            message += _tell_vendor(o, po)
    # The quotations bot is not started here: several RFQs may be cancelled in a row, and it runs every 5 minutes anyway
    return {"reference": po["name"], "was_po": was_po, "message": message.strip()}
