"""Add, change and archive vendors, products and vendor prices. Everything is saved in Odoo by the bot user."""
import re

from shared.odoo_client import OdooError

from .odoo_data import odoo

ANY = ["active", "in", [True, False]]       # Odoo hides archived records unless they are asked for
RATE_RE = re.compile(r"^(\d+(?:\.\d+)?)% GST P$")
VENDOR_FIELDS = ("name", "email", "phone", "street", "city", "zip")


class Refused(Exception):
    """The change is not possible; the text says why."""


def _do(what, fn, *args, **kw):
    """Run one Odoo change and turn its errors into a text a user can understand."""
    try:
        return fn(*args, **kw)
    except OdooError as e:
        text = str(e)
        if re.search(r"not allowed|administrator|access|permission", text, re.I):
            raise Refused(f"The bot user has no right to {what} in the ERP. Ask the administrator to run "
                          "base-data\\check_bot_rights.py") from None
        raise Refused(f"The ERP refused to {what}: {text.split(': ', 1)[-1]}") from None


def _name(v):
    return v[1] if v else ""


def _gst_state_code(o, state_id):
    """The two digits a GSTIN of this state starts with ('' when the ERP does not know them)."""
    try:
        code = o.read("res.country.state", [state_id], ["l10n_in_tin"])[0].get("l10n_in_tin")
        return str(code).zfill(2) if code else ""
    except OdooError:
        return ""


def _changes(old, new):
    """'email: a@x -> b@x' for the audit log."""
    return "; ".join(f"{k}: {old.get(k) or '-'} -> {new.get(k) or '-'}" for k in new if (old.get(k) or "") != (new.get(k) or ""))


# ---------------------------------------------------------------- lists for the forms
def _taxes(o):
    """{rate: {"purchase": id, "sale": id or None}} for GST inside the state (Odoo switches to IGST itself)."""
    rows = o.search_read("account.tax", [["company_id", "=", o.company_id], ["active", "=", True]], ["id", "name"])
    by_name = {t["name"]: t["id"] for t in rows}
    return {float(m.group(1)): {"purchase": tid, "sale": by_name.get(name[:-1] + "S")}
            for name, tid in by_name.items() if (m := RATE_RE.match(name))}


def options():
    o = odoo()
    states = o.search_read("res.country.state", [["country_id.code", "=", "IN"]], ["id", "name"], order="name")
    vendors = o.search_read("res.partner", [["supplier_rank", ">", 0]], ["id", "name"], order="name")
    products = o.search_read("product.product", [["purchase_ok", "=", True], ["default_code", "!=", False]],
                             ["id", "default_code", "name"], order="default_code")
    return {"states": [{"id": s["id"], "name": s["name"]} for s in states],
            "units": [{"id": u["id"], "name": u["name"]} for u in o.search_read("uom.uom", [], ["id", "name"], order="name")],
            "gst_rates": sorted(_taxes(o)),
            "vendors": [{"id": v["id"], "name": v["name"]} for v in vendors],
            "products": [{"id": p["id"], "name": f"[{p['default_code']}] {p['name']}"} for p in products]}


def archived():
    o = odoo()
    vendors = o.search_read("res.partner", [["supplier_rank", ">", 0], ["active", "=", False]], ["id", "name"], order="name")
    products = o.search_read("product.product", [["default_code", "!=", False], ["active", "=", False]],
                             ["id", "default_code", "name"], order="default_code")
    return {"vendors": [{"id": v["id"], "name": v["name"]} for v in vendors],
            "products": [{"id": p["id"], "name": f"[{p['default_code']}] {p['name']}"} for p in products]}


# ---------------------------------------------------------------- vendors
def _vendor(o, vid):
    found = o.search_read("res.partner", [["id", "=", vid], ["supplier_rank", ">", 0], ANY],
                          ["id", "active", "state_id", "vat", *VENDOR_FIELDS], limit=1)
    if not found:
        raise Refused("Vendor not found")
    return found[0]


def get_vendor(vid):
    v = _vendor(odoo(), vid)
    return {"id": v["id"], "active": v["active"], **{f: v[f] or "" for f in VENDOR_FIELDS},
            "state_id": v["state_id"][0] if v["state_id"] else None, "gstin": v["vat"] or ""}


def save_vendor(vid, data):
    """vid None = new vendor. Returns (id, text for the audit log)."""
    o = odoo()
    old = _vendor(o, vid) if vid else {}
    others = o.search_read("res.partner", [["supplier_rank", ">", 0], ["id", "!=", vid or 0], ANY], ["name", "email", "vat"])
    for x in others:
        # The bots find a vendor by its name, and a quotation by the sender's email address
        if x["name"].strip().lower() == data["name"].lower():
            raise Refused(f"There is already a vendor called {x['name']}")
        if (x["email"] or "").strip().lower() == data["email"].lower():
            raise Refused(f"This email address already belongs to {x['name']}. Each vendor needs its own, "
                          "so that replies are matched to the right RFQ")
        if data["gstin"] and (x["vat"] or "").upper() == data["gstin"]:
            raise Refused(f"This GSTIN already belongs to {x['name']}")
    state = o.search_read("res.country.state", [["id", "=", data["state_id"]], ["country_id.code", "=", "IN"]],
                          ["id", "name", "country_id"], limit=1)
    if not state:
        raise Refused("Choose a state")
    state = state[0]
    tin = _gst_state_code(o, state["id"])
    if data["gstin"] and tin and data["gstin"][:2] != tin:
        raise Refused(f"The GSTIN starts with {data['gstin'][:2]}, but the code of {state['name']} is {tin}")
    values = {**{f: data[f] or False for f in VENDOR_FIELDS}, "state_id": state["id"], "country_id": state["country_id"][0],
              "vat": data["gstin"] or False}
    readable = {**{f: data[f] for f in VENDOR_FIELDS}, "state": state["name"], "gstin": data["gstin"]}
    if vid:
        before = {**{f: old[f] for f in VENDOR_FIELDS}, "state": re.sub(r" \(\w+\)$", "", _name(old["state_id"])), "gstin": old["vat"]}
        _do("change this vendor", o.write, "res.partner", [vid], values)
        return vid, f"{old['name']}: {_changes(before, readable) or 'no change'}"
    new_id = _do("add a vendor", o.create, "res.partner", {**values, "is_company": True, "supplier_rank": 1})
    return new_id, f"{data['name']}: " + "; ".join(f"{k}: {v}" for k, v in readable.items() if v and k != "name")


def set_vendor_active(vid, active):
    o = odoo()
    v = _vendor(o, vid)
    if not active:
        busy = o.search_read("purchase.order", [["partner_id", "=", vid], "|", ["state", "in", ["draft", "sent", "to approve"]],
                                                "&", ["state", "=", "purchase"], ["receipt_status", "!=", "full"]], ["name"])
        if busy:
            raise Refused(f"{v['name']} still has open orders ({', '.join(b['name'] for b in busy[:5])}). "
                          "Finish or cancel them first")
    _do("archive this vendor" if not active else "restore this vendor", o.write, "res.partner", [vid], {"active": active})
    return v["name"]


# ---------------------------------------------------------------- products
def _product(o, pid):
    found = o.search_read("product.product", [["id", "=", pid], ANY],
                          ["id", "active", "default_code", "name", "uom_id", "supplier_taxes_id", "product_tmpl_id",
                           "qty_available"], limit=1)
    if not found:
        raise Refused("Product not found")
    return found[0]


def _rule(o, pid):
    found = o.search_read("stock.warehouse.orderpoint", [["product_id", "=", pid], ANY],
                          ["id", "product_min_qty", "product_max_qty"], limit=1)
    return found[0] if found else None


def get_product(pid):
    o = odoo()
    p, rule = _product(o, pid), _rule(o, pid)
    rate = next((r for r, t in _taxes(o).items() if t["purchase"] in p["supplier_taxes_id"]), None)
    return {"id": p["id"], "active": p["active"], "code": p["default_code"] or "", "name": p["name"], "uom_id": p["uom_id"][0],
            "gst_rate": rate, "min_qty": rule["product_min_qty"] if rule else 0, "max_qty": rule["product_max_qty"] if rule else 0}


def _save_rule(o, pid, low, high):
    rule = _rule(o, pid)
    values = {"product_min_qty": low, "product_max_qty": high}
    if rule:
        return _do("change the stock levels", o.write, "stock.warehouse.orderpoint", [rule["id"]], values)
    wh = o.search_read("stock.warehouse", [["company_id", "=", o.company_id]], ["id", "lot_stock_id"], limit=1)
    if not wh:
        raise Refused("No warehouse found in the ERP")
    # "manual": the VAAHINI bot decides about reorders, Odoo must not create RFQs itself
    return _do("set the stock levels", o.create, "stock.warehouse.orderpoint",
               {**values, "product_id": pid, "location_id": wh[0]["lot_stock_id"][0], "warehouse_id": wh[0]["id"],
                "trigger": "manual", "company_id": o.company_id})


def save_product(pid, data):
    """pid None = new product. Returns (id, text for the audit log, warning)."""
    o = odoo()
    old = get_product(pid) if pid else {}
    tax = _taxes(o).get(data["gst_rate"])
    if not tax:
        raise Refused(f"There is no {data['gst_rate']:g}% GST in the ERP")
    unit = o.search_read("uom.uom", [["id", "=", data["uom_id"]]], ["name"], limit=1)
    if not unit:
        raise Refused("Choose a unit")
    values = {"name": data["name"], "uom_id": data["uom_id"], "supplier_taxes_id": [(6, 0, [tax["purchase"]])],
              "taxes_id": [(6, 0, [tax["sale"]] if tax["sale"] else [])]}
    if pid:
        if values["uom_id"] == old["uom_id"]:
            values.pop("uom_id")
        tmpl = _product(o, pid)["product_tmpl_id"][0]
        _do("change this product", o.write, "product.template", [tmpl], values)
    else:
        same = o.search_read("product.product", [["default_code", "=ilike", data["code"]], ANY], ["name", "active"], limit=1)
        if same:
            raise Refused(f"Code {data['code']} is already used by {same[0]['name']}"
                          + ("" if same[0]["active"] else " (archived, you can restore it)"))
        tmpl = _do("add a product", o.create, "product.template",
                   {**values, "default_code": data["code"], "type": "consu", "is_storable": True, "purchase_ok": True,
                    "sale_ok": True, "standard_price": data["cost"] or 0, "company_id": o.company_id})
        pid = o.search_read("product.product", [["product_tmpl_id", "=", tmpl]], ["id"], limit=1)[0]["id"]
    warning = ""
    try:
        _save_rule(o, pid, data["min_qty"], data["max_qty"])
    except Refused as e:       # the product itself is saved
        warning = f"The product is saved, but not its stock levels. {e}"
    readable = {"name": data["name"], "unit": unit[0]["name"], "GST": f"{data['gst_rate']:g}%",
                "min": f"{data['min_qty']:g}", "max": f"{data['max_qty']:g}"}
    if not old:
        return pid, f"{data['code']}: " + "; ".join(f"{k}: {v}" for k, v in readable.items()), warning
    old_unit = o.search_read("uom.uom", [["id", "=", old["uom_id"]], ANY], ["name"], limit=1)
    before = {"name": old["name"], "unit": old_unit[0]["name"] if old_unit else "", "min": f"{old['min_qty']:g}",
              "max": f"{old['max_qty']:g}", "GST": f"{old['gst_rate']:g}%" if old["gst_rate"] is not None else ""}
    return pid, f"{old['code']}: {_changes(before, readable) or 'no change'}", warning


def set_product_active(pid, active):
    o = odoo()
    p = _product(o, pid)
    label = f"[{p['default_code']}] {p['name']}"
    if not active:
        lines = o.search_read("purchase.order.line",
                              [["product_id", "=", pid], ["order_id.state", "in", ["draft", "sent", "to approve", "purchase"]]],
                              ["order_id", "product_qty", "qty_received"])
        busy = sorted({l["order_id"][1] for l in lines if l["qty_received"] < l["product_qty"]})
        if busy:
            raise Refused(f"{label} is still on open orders ({', '.join(busy[:5])}). Finish or cancel them first")
        if abs(p["qty_available"]) > 0.001:
            raise Refused(f"There are still {p['qty_available']:g} in stock of {label}")
    _do("archive this product" if not active else "restore this product",
        o.write, "product.template", [p["product_tmpl_id"][0]], {"active": active})
    rule = _rule(o, pid)
    if rule:       # otherwise an archived product would still be reported as low stock
        _do("update the stock rule", o.write, "stock.warehouse.orderpoint", [rule["id"]], {"active": active})
    return label


# ---------------------------------------------------------------- vendor prices
def save_price(price_id, data):
    """price_id None = new. Returns the text for the audit log."""
    o = odoo()
    values = {"price": data["price"], "delay": data["lead_days"], "min_qty": data["min_qty"]}
    if price_id:
        old = _price(o, price_id)
        _do("change this price", o.write, "product.supplierinfo", [price_id], values)
        return (f"{_name(old['partner_id'])}, {_name(old['product_tmpl_id'])}: price {old['price']:g} -> {data['price']:g}; "
                f"days {old['delay']} -> {data['lead_days']}; min qty {old['min_qty']:g} -> {data['min_qty']:g}")
    vendor, product = _vendor(o, data["vendor_id"]), _product(o, data["product_id"])
    if not vendor["active"] or not product["active"]:
        raise Refused("This vendor or product is archived")
    tmpl = product["product_tmpl_id"][0]
    if o.search_read("product.supplierinfo", [["product_tmpl_id", "=", tmpl], ["partner_id", "=", vendor["id"]]], ["id"], limit=1):
        raise Refused(f"{vendor['name']} already has a price for this product. Change that one instead")
    _do("add a price", o.create, "product.supplierinfo",
        {**values, "product_tmpl_id": tmpl, "partner_id": vendor["id"], "company_id": o.company_id})
    return f"{vendor['name']}, [{product['default_code']}] {product['name']}: Rs {data['price']:g}, {data['lead_days']} days"


def _price(o, price_id):
    found = o.search_read("product.supplierinfo", [["id", "=", price_id]],
                          ["partner_id", "product_tmpl_id", "price", "delay", "min_qty"], limit=1)
    if not found:
        raise Refused("This price no longer exists")
    return found[0]


def delete_price(price_id):
    o = odoo()
    old = _price(o, price_id)
    _do("remove this price", o.call, "product.supplierinfo", "unlink", [price_id])
    return f"{_name(old['partner_id'])}, {_name(old['product_tmpl_id'])}: Rs {old['price']:g} removed"
