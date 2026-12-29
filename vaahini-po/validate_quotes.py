"""Prajna step 4: check every extracted quotation against the Odoo RFQ and the supplier master.

Python only, no AI. Nothing is blocked: the results go to the RFQ history and to the approval pop-up.
  problem = differs from Odoo, the manager must look at it
  check   = information is missing, so it could not be compared
"""
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.odoo_client import OdooClient  # noqa: E402

NAME_MATCH = 0.75      # 1.0 = identical company names
COMPANY_WORDS = {"pvt", "private", "ltd", "limited", "llp", "co", "company", "m/s", "ms", "the", "and"}
_odoo = None


def _client():
    global _odoo
    if _odoo is None:
        _odoo = OdooClient()
    return _odoo


def _same_company(a, b):
    def key(name):
        words = re.sub(r"[^a-z0-9/ ]", " ", str(name).lower()).split()
        return " ".join(w for w in words if w not in COMPANY_WORDS)
    x, y = key(a), key(b)
    return bool(x and y) and (x in y or y in x or SequenceMatcher(None, x, y).ratio() >= NAME_MATCH)


def validate_quote(quote):
    """Add quote["checks"] = [{"level", "text", "line_id"}] and return the quote."""
    odoo = _client()
    checks = []

    def add(level, text, line_id=None):
        checks.append({"level": level, "text": text, "line_id": line_id})

    # ---- supplier master
    po = odoo.read("purchase.order", [quote["po_id"]], ["partner_id"])[0]
    partner = odoo.read("res.partner", [po["partner_id"][0]], ["name", "vat"])[0]
    master = re.sub(r"[^A-Z0-9]", "", (partner["vat"] or "").upper())
    quoted = quote.get("supplier_gstin")
    if quoted and master and quoted != master:
        add("problem", f"GSTIN {quoted} in the quotation differs from the supplier master ({master})")
    elif not quoted:
        add("check", "no valid GSTIN in the quotation")
    elif not master:
        add("check", "GSTIN is missing in the supplier master, so it could not be compared")
    if quote.get("supplier_name") and not _same_company(quote["supplier_name"], partner["name"]):
        add("problem", f"quotation is from '{quote['supplier_name']}', the RFQ was sent to '{partner['name']}'")

    # ---- RFQ lines
    lines = {l["id"]: l for l in odoo.search_read(
        "purchase.order.line", [["order_id", "=", quote["po_id"]]],
        ["id", "product_id", "product_qty", "price_subtotal", "price_total"])}
    seen = set()
    for q in quote["lines"]:
        l = lines.get(q["line_id"])
        if not l:
            continue
        seen.add(q["line_id"])
        code = l["product_id"][1].split("]")[0].strip("[")
        if q.get("effective_unit_price") is None:
            add("problem", f"{code}: no price in the quotation", q["line_id"])
        elif q["effective_unit_price"] <= 0:
            add("problem", f"{code}: price is zero or negative", q["line_id"])
        if q.get("quoted_qty") is None:
            add("check", f"{code}: quantity not stated in the quotation", q["line_id"])
        elif abs(q["quoted_qty"] - l["product_qty"]) > 0.001:
            add("problem", f"{code}: quoted for {q['quoted_qty']:g}, the RFQ asks for {l['product_qty']:g}", q["line_id"])
        if q.get("gst_percent") is None:
            add("check", f"{code}: GST rate not stated in the quotation", q["line_id"])
        elif l["price_subtotal"]:
            odoo_gst = round((l["price_total"] / l["price_subtotal"] - 1) * 100, 1)
            if abs(odoo_gst - q["gst_percent"]) > 0.2:
                add("problem", f"{code}: GST {q['gst_percent']:g}% in the quotation, {odoo_gst:g}% in Odoo", q["line_id"])
    for lid in lines:
        if lid not in seen:
            add("problem", f"{lines[lid]['product_id'][1]}: not in the quotation", lid)
    if quote.get("gst_included") is None:
        add("check", "the supplier does not say whether prices include GST (treated as extra)")

    quote["checks"] = checks
    return quote


def checks_text(quote):
    """One line for the robot log."""
    checks = quote.get("checks") or []
    return "all OK" if not checks else "; ".join(f"{c['level'].upper()}: {c['text']}" for c in checks)
