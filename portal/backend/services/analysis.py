"""Data for the Quotation Analysis page: saved comparisons, their status and the documents in Odoo."""
import sys
from pathlib import Path

from ..config import ROOT
from . import approvals
from .odoo_data import odoo

PO_DIR = str(ROOT / "vaahini-po")
if PO_DIR not in sys.path:
    sys.path.insert(0, PO_DIR)
import analysis_store as store  # noqa: E402
import report_pdf  # noqa: E402


def _waiting():
    """The UC1 approval that is waiting now, or None."""
    return next((x for x in approvals.pending_list() if x["key"] == "uc1" and x["pending"]), None)


def _add_waiting_one(waiting):
    """A comparison made before this page existed is saved the first time the page is opened."""
    if waiting and store.WORKFLOW_RE.match(waiting["workflow"]) and not store.load(waiting["workflow"]):
        try:
            store.save_current()
        except (OSError, ValueError):
            pass


def _status(item, waiting):
    decision = item.get("decision")
    if decision:
        return decision["decision"], "Approved" if decision["decision"] == "approved" else "Rejected"
    if waiting and waiting["workflow"] == item["workflow"]:
        return "waiting", "Waiting for Management" if waiting.get("stage") == "management" else "Waiting for Procurement Manager"
    return "closed", "Closed without a decision"


def list_analyses():
    waiting = _waiting()
    _add_waiting_one(waiting)
    out = []
    for x in store.list_all():
        status, label = _status(x, waiting)
        out.append({"id": x["workflow"], "created": x["created"], "request": x.get("origin", "").replace("UC1 ", ""),
                    "products": [f"{p['product']} x {p['qty']:g}" for p in x["comparison"]],
                    "quotes": sum(len(p["quotes"]) for p in x["comparison"]),
                    "recommended": sorted({s["vendor"] for s in x["selection"]}),
                    "total": x["grand_total"], "warnings": len(x.get("warnings") or []),
                    "mismatches": sum(1 for p in x["comparison"] for q in p["quotes"] if q.get("spec_status") == "mismatch"),
                    "status": status, "status_label": label})
    return out


def get_analysis(workflow):
    waiting = _waiting()
    _add_waiting_one(waiting)
    x = store.load(workflow)
    if not x:
        return None
    x["status"], x["status_label"] = _status(x, waiting)
    names = sorted({q["rfq"] for p in x["comparison"] for q in p["quotes"]})
    orders = {o["id"]: o for o in odoo().search_read("purchase.order", [["name", "in", names]], ["name", "state"])}
    files = odoo().search_read("ir.attachment", [["res_model", "=", "purchase.order"], ["res_id", "in", list(orders)]],
                               ["name", "mimetype", "res_id"], order="id") if orders else []
    x["rfqs"] = {po["name"]: {"id": oid, "state": po["state"], "files": [{"id": f["id"], "name": f["name"], "type": f["mimetype"]} for f in files
                                              if f["res_id"] == oid and not f["name"].startswith("Supplier_Comparison_")]}
                 for oid, po in orders.items()}
    return x


def report_file(workflow):
    """Path of the PDF report (made now if the robot has not made it yet), or None."""
    data = store.load(workflow)
    if not data:
        return None
    name = f"Supplier_Comparison_{workflow}"
    path = store.OUT / "reports" / f"{name}.pdf"
    return path if path.exists() else Path(report_pdf.build_report_pdf(store.OUT, name, data))
