"""Fill the GSTIN of the demo vendors in Odoo (made-up numbers), so quotations can be checked against it.
Vendors that already have a GSTIN are not changed.   python base-data\\set_vendor_gstin.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.odoo_client import OdooClient  # noqa: E402

GSTIN = {
    "Sri Lakshmi Traders": "29AABCS1429B1Z5",
    "Karnataka Industrial Supplies": "29AACCK2087P1ZQ",
    "Mysore Packaging Co": "29AAECM3391D1Z2",
    "Chennai Steel & Fasteners": "33AAGCC4512R1Z8",
    "Pune Electricals Pvt Ltd": "27AAFCP6620H1Z4",
}

if __name__ == "__main__":
    odoo = OdooClient()
    for name, gstin in GSTIN.items():
        found = odoo.search_read("res.partner", [["name", "=", name], ["supplier_rank", ">", 0]], ["id", "vat"], limit=1)
        if not found:
            print(f"{name}: not found in Odoo")
        elif found[0]["vat"]:
            print(f"{name}: already {found[0]['vat']}")
        else:
            odoo.write("res.partner", [found[0]["id"]], {"vat": gstin})
            print(f"{name}: set to {gstin}")
