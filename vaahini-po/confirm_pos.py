"""Library of uc1_update_po.robot: apply the approved supplier selection in Odoo (Prajna step 9)."""
import json
from pathlib import Path

from shared.odoo_client import OdooClient

_odoo = None


def _client():
    global _odoo
    if _odoo is None:
        _odoo = OdooClient()
    return _odoo


def _po_template(odoo):
    """Odoo's 'Purchase Order' email template (not the RFQ or reminder one)."""
    found = odoo.search_read("mail.template",
                             [["model", "=", "purchase.order"],
                              ["name", "ilike", "Purchase Order"],
                              ["name", "not ilike", "Quotation"],
                              ["name", "not ilike", "Reminder"]],
                             ["id", "name"], limit=1)
    return found[0]["id"] if found else None


def _note(odoo, po_id, text):
    odoo.call("purchase.order", "message_post", [po_id], body=text,
              message_type="comment", subtype_xmlid="mail.mt_note")

def close_approval_activities():
    """Mark the manager's 'Approve supplier selection' To-Do as done (approval came via workflow)."""
    odoo = _client()
    closed = 0
    try:
        acts = odoo.search_read("mail.activity",
                                [["res_model", "=", "purchase.order"],
                                 ["summary", "ilike", "Approve supplier selection"]], ["id"])
        for a in acts:
            odoo.call("mail.activity", "action_feedback", [a["id"]],
                      feedback="Approved via VAAHINI approval workflow")
            closed += 1
    except Exception as e:
        print(f"  (could not close approval activity: {e})")
    return closed


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- keywords of uc1_update_po.robot
def load_approved_selection(folder):
    """What the manager approved. Fails when there is no recorded approval for exactly this selection."""
    job = _read(Path(folder) / "po_update_request.json")
    decision = _read(Path(folder) / "approval_decision.json")
    if not job:
        raise AssertionError("There is no approved supplier selection to apply")
    if decision.get("decision") != "approved" or decision.get("selection") != job["selection"]:
        raise AssertionError("This supplier selection is not approved - nothing was changed in the ERP")
    chosen = {s["rfq"] for s in job["selection"]}
    job["rfqs"] = sorted(chosen) + sorted(set(job["all_rfqs"]) - chosen)
    return job


def update_rfq_after_approval(name, job):
    """Approved RFQ: keep the selected lines, confirm it as a purchase order and email it. Other RFQ: cancel it."""
    odoo = _client()
    selected = {s["line_id"] for s in job["selection"] if s["rfq"] == name}
    po = odoo.search_read("purchase.order", [["name", "=", name]],
                          ["id", "state", "partner_id", "order_line"], limit=1)
    if not po:
        return {"rfq": name, "vendor": "-", "action": "NOT FOUND"}
    po = po[0]
    vendor = po["partner_id"][1]
    # Confirmed in an earlier run that stopped before the email and the note: finish those now
    unfinished = selected and po["state"] == "purchase" and not odoo.search_read(
        "mail.message", [["model", "=", "purchase.order"], ["res_id", "=", po["id"]],
                         ["body", "ilike", "Purchase Order confirmed"]], ["id"], limit=1)
    if po["state"] in ("purchase", "done", "cancel", "to approve") and not unfinished:
        return {"rfq": name, "vendor": vendor, "action": f"SKIPPED (already {po['state']})"}

    if not selected:
        odoo.call("purchase.order", "button_cancel", [po["id"]])
        _note(odoo, po["id"], "<p><b>RFQ cancelled</b> - supplier not selected in the "
                              "approved comparison (VAAHINI bot).</p>")
        return {"rfq": name, "vendor": vendor, "action": "CANCELLED"}

    remove = [] if unfinished else [l for l in po["order_line"] if l not in selected]
    if remove:
        odoo.write("purchase.order", [po["id"]], {"order_line": [(2, l) for l in remove]})
    if not unfinished:
        odoo.call("purchase.order", "button_confirm", [po["id"]])

    email = "-"
    template = _po_template(odoo)
    if template:
        odoo.call("mail.template", "send_mail", [template], po["id"], force_send=True)
        email = "sent"

    done = odoo.read("purchase.order", [po["id"]], ["state", "amount_total", "picking_ids"])[0]
    receipts = [p["name"] for p in odoo.read("stock.picking", done["picking_ids"], ["name"])] \
        if done["picking_ids"] else []
    _note(odoo, po["id"], f"<p><b>Purchase Order confirmed</b> after Procurement Manager "
                          f"approval (VAAHINI bot). Lines removed: {len(remove)}. "
                          f"Receipt(s): {', '.join(receipts) or '-'}</p>")
    close_approval_activities()
    return {"rfq": name, "vendor": vendor,
            "action": "CONFIRMED" if done["state"] == "purchase" else done["state"].upper(),
            "lines_removed": len(remove), "amount_total": done["amount_total"],
            "receipts": receipts, "email": email}


def save_update_result(folder, job, result):
    """Add one RFQ's result to po_confirmation.json. A repeated run keeps the first real result."""
    path = Path(folder) / "po_confirmation.json"
    data = _read(path)
    if not isinstance(data, dict) or data.get("workflow") != job["workflow"]:
        data = {"workflow": job["workflow"], "results": []}
    old = next((r for r in data["results"] if r["rfq"] == result["rfq"]), None)
    if old and result["action"].startswith("SKIPPED"):
        return
    data["results"] = [r for r in data["results"] if r["rfq"] != result["rfq"]] + [result]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def check_all_approved_orders_confirmed(folder, job):
    """Read the approved orders again from Odoo: each one must really be a purchase order now."""
    names = sorted({s["rfq"] for s in job["selection"]})
    found = {o["name"]: o["state"] for o in _client().search_read("purchase.order", [["name", "in", names]], ["name", "state"])}
    wrong = {n: found.get(n, "not found") for n in names if found.get(n) not in ("purchase", "done", "to approve")}
    if wrong:
        raise AssertionError(f"Not confirmed in the ERP: {wrong}")
