"""Which sent RFQs still need a quotation, and saving a quotation that a person typed in the portal."""
from pathlib import Path

import ai_quotes
import quote_files as qf
import requirements_store as reqs
import validate_quotes

HERE = Path(__file__).resolve().parent
QUOTES_DIR = HERE / "input" / "quotes"
EXTRACTED = HERE / "output" / "quotes_extracted.json"
BY_AI, BY_HAND, FAILED, RECEIVED = ("Quotation extracted by AI", "Quotation entered by hand",
                                    "AI could not read the quotation", "Quotation email received")


def ordered_products(odoo, origins):
    """{origin: {product ids}} that are already on a confirmed PO of the same purchase request."""
    out = {}
    pos = odoo.search_read("purchase.order", [["origin", "in", list(origins)], ["state", "in", ["purchase", "done"]]],
                           ["id", "origin"]) if origins else []
    by_id = {p["id"]: p["origin"] for p in pos}
    for l in odoo.search_read("purchase.order.line", [["order_id", "in", list(by_id)]], ["order_id", "product_id"]) \
            if by_id else []:
        if l["product_id"]:
            out.setdefault(by_id[l["order_id"][0]], set()).add(l["product_id"][0])
    return out


def still_needed(odoo, rfqs):
    """Leave out RFQs whose products were all ordered already from another vendor (never order twice).
    rfqs: dicts with id and origin."""
    ordered = ordered_products(odoo, {r["origin"] for r in rfqs})
    if not ordered:
        return list(rfqs)
    products = {}
    for l in odoo.search_read("purchase.order.line", [["order_id", "in", [r["id"] for r in rfqs]]],
                              ["order_id", "product_id"]):
        if l["product_id"]:
            products.setdefault(l["order_id"][0], set()).add(l["product_id"][0])
    return [r for r in rfqs if not products.get(r["id"]) or products[r["id"]] - ordered.get(r["origin"], set())]


def _notes(odoo, ids, text):
    rows = odoo.search_read("mail.message", [["model", "=", "purchase.order"], ["res_id", "in", ids],
                                             ["body", "ilike", text]], ["res_id"]) if ids else []
    return {r["res_id"] for r in rows}


def list_unread(odoo):
    """Sent RFQs without a usable quotation: not answered yet, or the AI could not read the answer."""
    rfqs = still_needed(odoo, odoo.search_read(
        "purchase.order", [["origin", "=like", "UC1 %"], ["state", "=", "sent"]],
        ["id", "name", "partner_id", "origin", "create_date"], order="id desc"))
    ids = [r["id"] for r in rfqs]
    read = _notes(odoo, ids, BY_AI) | _notes(odoo, ids, BY_HAND)
    rfqs = [r for r in rfqs if r["id"] not in read]
    ids = [r["id"] for r in rfqs]
    failed, received = _notes(odoo, ids, FAILED), _notes(odoo, ids, RECEIVED)
    asked, lines = reqs.load(), {}
    for l in odoo.search_read("purchase.order.line", [["order_id", "in", ids]], ["id", "order_id", "product_id", "product_qty"],
                              order="id") if ids else []:
        if not l["product_id"]:
            continue
        need = asked.get(str(l["id"])) or {}
        lines.setdefault(l["order_id"][0], []).append({
            "line_id": l["id"], "product": l["product_id"][1], "qty": l["product_qty"],
            "asked": {k: need.get(k) or "" for k in ("specification", "warranty", "payment_terms", "required_by")}})
    out = []
    for r in rfqs:
        status = "failed" if r["id"] in failed else "received" if r["id"] in received else "waiting"
        email = QUOTES_DIR / f"{r['name']}.txt"
        out.append({"id": r["id"], "rfq": r["name"], "vendor": r["partner_id"][1], "origin": r["origin"],
                    "request": r["origin"].replace("UC1 ", ""), "created": r["create_date"], "status": status,
                    "lines": lines.get(r["id"], []),
                    "email": email.read_text(encoding="utf-8", errors="replace")[:20000] if email.exists() else "",
                    "files": [f.name for f in document_files(r["name"])]})
    return out


def document_files(rfq):
    folder = QUOTES_DIR / "files" / qf.safe_name(rfq)
    return sorted(f for f in folder.iterdir() if f.is_file()) if folder.is_dir() else []


def save_manual_quote(odoo, rfq, data, person, source):
    """data has the same shape as the AI's answer, so prices, GST and checks are handled by the same code."""
    open_now = {x["rfq"]: x for x in list_unread(odoo)}
    if rfq not in open_now:
        raise ValueError(f"{rfq} no longer needs a quotation (already read, ordered or cancelled)")
    po = {"id": open_now[rfq]["id"], "partner_id": [0, open_now[rfq]["vendor"]]}
    lines = odoo.search_read("purchase.order.line", [["order_id", "=", po["id"]]],
                             ["id", "product_id", "product_qty", "price_subtotal", "price_total"])
    quote = ai_quotes.build_quote(rfq, po, lines, data)
    if not any(l["effective_unit_price"] for l in quote["lines"]):
        raise ValueError("Enter the price of at least one product")
    quote.update(entered_by=person, entry_source=source)
    quote = validate_quotes.validate_quote(quote)
    ai_quotes.save_extracted_quotes([quote], EXTRACTED)     # first: the comparison needs it as soon as the note exists
    ai_quotes.update_rfq_from_quote(quote)
    return quote
