"""Prajna step 7: attach the comparison report and each vendor's original quotation to the RFQ in Odoo.

Safe to run again: a file that is already on the RFQ (same name and content) is not added twice."""
import base64
import hashlib
import html
import json
import mimetypes
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (str(HERE.parent), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)
import report_pdf  # noqa: E402
from shared.odoo_client import OdooClient  # noqa: E402

ALLOWED = {".pdf", ".xlsx", ".xlsm", ".xls", ".csv", ".png", ".jpg", ".jpeg", ".doc", ".docx", ".txt"}
MAX_MB = 20
_odoo = None


def _client():
    global _odoo
    if _odoo is None:
        _odoo = OdooClient()
    return _odoo


def create_comparison_report(folder):
    """PDF of the current comparison, named after its workflow (uc1-YYYYMMDD-HHMMSS)."""
    workflow = (Path(folder) / "uc1_current_thread.txt").read_text(encoding="utf-8").strip()
    return report_pdf.build_report_pdf(folder, f"Supplier_Comparison_{workflow}")


def rfqs_in_comparison(folder):
    data = json.loads((Path(folder) / "supplier_comparison.json").read_text(encoding="utf-8"))
    return sorted({q["rfq"] for p in data["comparison"] for q in p["quotes"]})


def quotation_files(rfq, quotes_dir):
    """The vendor's original files; the saved email itself when it had no attachment."""
    folder = Path(quotes_dir) / "files" / rfq
    files = sorted(f for f in folder.iterdir() if f.is_file()) if folder.is_dir() else []
    email = Path(quotes_dir) / f"{rfq}.txt"
    return files or ([email] if email.exists() else [])


def attach_documents(rfq, report, quotes_dir):
    """Attach the report and the vendor's quotation to one RFQ. Returns {"added", "already", "skipped"}."""
    odoo = _client()
    po = odoo.search_read("purchase.order", [["name", "=", rfq]], ["id"], limit=1)
    if not po:
        raise ValueError(f"RFQ {rfq} not found in Odoo")
    po_id = po[0]["id"]
    have = {(a["name"], a["checksum"]) for a in odoo.search_read(
        "ir.attachment", [["res_model", "=", "purchase.order"], ["res_id", "=", po_id]], ["name", "checksum"])}
    done, ids = {"added": [], "already": [], "skipped": []}, []
    for path in [Path(report)] + quotation_files(rfq, quotes_dir):
        name = f"Quotation_email_{rfq}.txt" if path.name == f"{rfq}.txt" else path.name
        if path.suffix.lower() not in ALLOWED or path.stat().st_size > MAX_MB * 1024 * 1024:
            done["skipped"].append(name)
            continue
        data = path.read_bytes()
        # One report per workflow (its name is unique); a PDF made again differs only in its creation time
        report_there = path == Path(report) and any(n == name for n, _ in have)
        if report_there or (name, hashlib.sha1(data).hexdigest()) in have:   # Odoo stores the SHA-1 of every attachment
            done["already"].append(name)
            continue
        ids.append(odoo.create("ir.attachment", {
            "name": name, "res_model": "purchase.order", "res_id": po_id,
            "mimetype": mimetypes.guess_type(name)[0] or "application/octet-stream",
            "datas": base64.b64encode(data).decode()}))
        done["added"].append(name)
    if ids:
        text = "<br/>".join(html.escape(n) for n in done["added"])
        if done["skipped"]:
            text += "<br/>Not attached (file type or size): " + html.escape(", ".join(done["skipped"]))
        odoo.call("purchase.order", "message_post", [po_id],
                  body=f"<p><b>Quotation documents attached</b> by VAAHINI bot</p><p>{text}</p>",
                  attachment_ids=ids, message_type="comment", subtype_xmlid="mail.mt_note")
    return done
