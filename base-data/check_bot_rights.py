"""Can the bot user maintain vendors, products, prices and stock levels in Odoo?

  python base-data\\check_bot_rights.py           only checks, changes nothing
  python base-data\\check_bot_rights.py --grant   gives the bot ONLY the missing rights (asks for the Odoo admin password)
"""
import getpass
import sys
import xmlrpc.client
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.odoo_client import OdooClient, OdooError  # noqa: E402

# model -> (what for, operations, Odoo group that gives the right)
NEEDED = {
    "res.partner": ("vendors", ("create", "write"), "base.group_partner_manager"),
    "product.template": ("products", ("create", "write"), "purchase.group_purchase_manager"),
    "product.supplierinfo": ("vendor prices", ("create", "write", "unlink"), "purchase.group_purchase_manager"),
    "stock.warehouse.orderpoint": ("stock levels", ("create", "write"), "stock.group_stock_manager"),
}


def allowed(o, model, operation):
    try:
        return bool(o.call(model, "has_access", [], operation))
    except OdooError:
        return bool(o.call(model, "check_access_rights", operation, raise_exception=False))   # older Odoo versions


def check():
    o, groups = OdooClient(), set()
    print(f"Bot user: {o.user}")
    for model, (label, operations, group) in NEEDED.items():
        missing = [op for op in operations if not allowed(o, model, op)]
        print(f"  {'MISSING' if missing else 'OK     '}  {label}" + (f" ({', '.join(missing)})" if missing else ""))
        if missing:
            groups.add(group)
    return o, sorted(groups)


def grant(o, groups):
    login = input("Odoo administrator login [admin]: ").strip() or "admin"
    password = getpass.getpass("Password (not shown): ")
    uid = xmlrpc.client.ServerProxy(f"{o.url}/xmlrpc/2/common").authenticate(o.db, login, password, {})
    if not uid:
        raise SystemExit("Login failed - nothing was changed")
    models = xmlrpc.client.ServerProxy(f"{o.url}/xmlrpc/2/object", allow_none=True)

    def call(model, method, *args, **kw):
        return models.execute_kw(o.db, uid, password, model, method, list(args), kw)

    ids = []
    for g in groups:
        module, name = g.split(".")
        ref = call("ir.model.data", "search_read", [["module", "=", module], ["name", "=", name]], fields=["res_id"], limit=1)
        if not ref:
            raise SystemExit(f"Group {g} not found in Odoo - nothing was changed")
        ids.append(ref[0]["res_id"])
    fields = call("res.users", "fields_get", [], attributes=["type"])
    field = "group_ids" if "group_ids" in fields else "groups_id"
    call("res.users", "write", [o.uid], {field: [(4, i) for i in ids]})
    print(f"Given to {o.user}: {', '.join(groups)}\n\nChecking again:")


if __name__ == "__main__":
    client, missing_groups = check()
    if not missing_groups:
        print("Everything needed is there.")
    elif "--grant" in sys.argv:
        grant(client, missing_groups)
        _, left = check()
        print("Everything needed is there." if not left else "Some rights are still missing.")
    else:
        print("\nTo give the bot only the missing rights, run:\n  python base-data\\check_bot_rights.py --grant")
