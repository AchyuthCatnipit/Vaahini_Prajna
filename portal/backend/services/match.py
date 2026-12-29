"""3-way match: Purchase Order <-> Goods Receipt <-> Vendor Invoice (bill), one row per PO line.

Checks for every confirmed PO line:
  1. Goods Receipt vs PO   : received quantity vs ordered quantity
  2. Invoice vs Receipt    : billed quantity vs received quantity (never pay for goods not received)
  3. Invoice vs PO price   : billed unit price vs PO unit price
Vendor bills are read from Odoo (account.move, type in_invoice) linked to the PO lines, so bills created
by hand in Odoo or by the invoice use case are picked up automatically.
"""
from .odoo_data import odoo

PRICE_TOL_PCT = 1.0     # billed price may differ from the PO price by up to 1 % (rounding)
PRICE_TOL_ABS = 1.0     # ... or by up to Rs 1 per unit
LIVE = ("purchase", "done")


def _eq(a, b):
    return abs((a or 0) - (b or 0)) < 1e-6


def _receipt_check(ordered, received):
    if received <= 0:
        return "Waiting for delivery", "info"
    if _eq(received, ordered):
        return "Fully received", "success"
    if received < ordered:
        return f"Short - {ordered - received:g} on backorder", "warning"
    return f"Excess - {received - ordered:g} extra", "error"


def _invoice_qty_check(received, invoiced):
    if invoiced <= 0:
        return ("Waiting for invoice", "info") if received > 0 else ("-", "default")
    if received <= 0:
        return "Invoice before goods received", "error"
    if _eq(invoiced, received):
        return "Billed = received", "success"
    if invoiced > received:
        return f"Billed {invoiced - received:g} more than received", "error"
    return f"Partly billed ({invoiced:g} of {received:g})", "info"


def _price_check(po_price, bill_price):
    if bill_price is None:
        return "-", "default"
    diff = bill_price - po_price
    if abs(diff) <= max(PRICE_TOL_ABS, abs(po_price) * PRICE_TOL_PCT / 100):
        return "Price matches PO", "success"
    return f"Price differs (Rs {bill_price:,.2f} vs PO Rs {po_price:,.2f})", "error"


def _overall(ordered, received, invoiced, rc_tone, iq_tone, pr_tone):
    if "error" in (rc_tone, iq_tone, pr_tone):
        return "Mismatch - hold payment", "error"
    if invoiced <= 0:
        return ("Waiting for delivery", "info") if received <= 0 else ("Waiting for invoice", "info")
    if iq_tone == "info":
        return "Partly invoiced", "info"
    if _eq(received, ordered):
        return "3-way matched - OK to pay", "success"
    return "Matched for received qty - rest on backorder", "warning"


def match(limit=500):
    o = odoo()
    pos = o.search_read("purchase.order", [["state", "in", list(LIVE)]],
                        ["id", "name", "origin", "partner_id", "date_approve"], order="id desc", limit=limit)
    po_by_id = {p["id"]: p for p in pos}
    if not po_by_id:
        return []
    lines = o.search_read("purchase.order.line", [["order_id", "in", list(po_by_id)], ["display_type", "=", False]],
                          ["id", "order_id", "product_id", "product_qty", "qty_received", "price_unit"])
    bills = o.search_read("account.move.line",
                          [["purchase_line_id", "in", [l["id"] for l in lines]],
                           ["move_id.move_type", "=", "in_invoice"], ["parent_state", "!=", "cancel"]],
                          ["purchase_line_id", "quantity", "price_unit", "move_id", "parent_state"]) if lines else []
    by_line = {}
    for b in bills:
        by_line.setdefault(b["purchase_line_id"][0], []).append(b)

    rows = []
    for l in lines:
        po = po_by_id[l["order_id"][0]]
        ordered, received = l["product_qty"], l["qty_received"]
        bl = by_line.get(l["id"], [])
        invoiced = sum(b["quantity"] for b in bl)
        bill_price = (sum(b["quantity"] * b["price_unit"] for b in bl) / invoiced) if invoiced else None
        rc, rc_tone = _receipt_check(ordered, received)
        iq, iq_tone = _invoice_qty_check(received, invoiced)
        pc, pc_tone = _price_check(l["price_unit"], bill_price)
        overall, tone = _overall(ordered, received, invoiced, rc_tone, iq_tone, pc_tone)
        rows.append({
            "id": l["id"],
            "po": po["name"], "po_id": po["id"], "vendor": po["partner_id"][1],
            "source": po.get("origin") or "", "approved": po.get("date_approve"),
            "product": l["product_id"][1],
            "ordered": ordered, "po_price": l["price_unit"],
            "received": received,
            "invoiced": invoiced, "bill_price": round(bill_price, 2) if bill_price is not None else None,
            "bills": sorted({b["move_id"][1] + (" (draft)" if b["parent_state"] == "draft" else "") for b in bl}),
            "receipt_check": rc, "receipt_tone": rc_tone,
            "invoice_check": iq, "invoice_tone": iq_tone,
            "price_check": pc, "price_tone": pc_tone,
            "overall": overall, "overall_tone": tone,
        })
    return rows