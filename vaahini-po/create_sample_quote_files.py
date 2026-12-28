"""Demo vendors for Prajna: reply to every open RFQ with a PDF, an Excel or a scanned PDF quotation.

  python vaahini-po\\create_sample_quote_files.py

Only RFQs that are sent and have no reply yet get one. Prices are made up from the RFQ price.
"""
import io
import smtplib
import sys
from datetime import date
from email.message import EmailMessage
from pathlib import Path

import pymupdf as fitz
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.odoo_client import OdooClient  # noqa: E402

SMTP_HOST, SMTP_PORT = "localhost", 1025
BOT_EMAIL = "bot@vaahini.local"
KINDS = ["PDF", "Excel", "scanned PDF"]
FACTOR = [0.96, 1.00, 1.04]
DAYS = [5, 3, 7]
WARRANTY = ["12 months", "6 months", "No warranty"]
PAYMENT = ["30 days credit", "50% advance, 50% on delivery", "100% advance"]


def make_pdf(q):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, q["vendor"])
    c.setFont("Helvetica", 10)
    y -= 18
    c.drawString(50, y, f"GSTIN: {q['gstin']}")
    c.drawRightString(545, y, f"Date: {date.today():%d-%m-%Y}")
    y -= 30
    c.setFont("Helvetica-Bold", 13)
    c.drawString(50, y, f"QUOTATION - your RFQ {q['rfq']}")
    y -= 28
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Item")
    for x, t in ((365, "Qty"), (450, "Rate (Rs)"), (545, "Amount (Rs)")):
        c.drawRightString(x, y, t)
    c.line(50, y - 5, 545, y - 5)
    c.setFont("Helvetica", 10)
    for name, qty, price in q["lines"]:
        y -= 20
        c.drawString(50, y, name[:55])
        c.drawRightString(365, y, f"{qty:g}")
        c.drawRightString(450, y, f"{price:.2f}")
        c.drawRightString(545, y, f"{qty * price:,.2f}")
    y -= 35
    for t in terms(q):
        c.drawString(50, y, f"{t[0]}: {t[1]}")
        y -= 16
    c.save()
    return buf.getvalue()


def make_scan(q):
    """The same PDF as a picture: no text inside, like a scanned paper."""
    out = fitz.open()
    with fitz.open(stream=make_pdf(q), filetype="pdf") as doc:
        for page in doc:
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, stream=page.get_pixmap(dpi=130).tobytes("jpeg"))
    return out.tobytes()


def make_excel(q):
    wb = Workbook()
    ws = wb.active
    ws.title = "Quotation"
    ws.append([q["vendor"]])
    ws.append(["GSTIN", q["gstin"]])
    ws.append(["Your RFQ", q["rfq"]])
    ws.append([])
    ws.append(["Item", "Qty", "Rate per unit (Rs)", "Amount (Rs)"])
    for name, qty, price in q["lines"]:
        ws.append([name, qty, price, round(qty * price, 2)])
    ws.append([])
    for t in terms(q):
        ws.append(list(t))
    ws.column_dimensions["A"].width = 45
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def terms(q):
    return [("GST", "18% extra"), ("Delivery", f"{q['days']} days from PO date"), ("Warranty", q["warranty"]),
            ("Payment terms", q["payment"]), ("Quotation valid for", "15 days")]


def main():
    odoo = OdooClient()
    rfqs = odoo.search_read("purchase.order", [["origin", "=like", "UC1 %"], ["state", "=", "sent"]],
                            ["id", "name", "partner_id"], order="id")
    replied = {m["res_id"] for m in odoo.search_read(
        "mail.message", [["model", "=", "purchase.order"], ["res_id", "in", [r["id"] for r in rfqs]],
                         ["body", "ilike", "Quotation email received"]], ["res_id"])} if rfqs else set()
    rfqs = [r for r in rfqs if r["id"] not in replied]
    if not rfqs:
        raise SystemExit("No sent RFQs are waiting for a quotation - create a new purchase request first.")

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as smtp:
        for i, r in enumerate(rfqs):
            k = i % 3
            partner = odoo.read("res.partner", [r["partner_id"][0]], ["name", "email", "vat"])[0]
            if not partner["email"]:
                print(f"{r['name']}: skipped, {partner['name']} has no email in Odoo")
                continue
            lines = odoo.search_read("purchase.order.line", [["order_id", "=", r["id"]]],
                                     ["product_id", "product_qty", "price_unit"])
            q = {"rfq": r["name"], "vendor": partner["name"], "gstin": partner["vat"] or "-",
                 "days": DAYS[k], "warranty": WARRANTY[k], "payment": PAYMENT[k],
                 "lines": [(l["product_id"][1], l["product_qty"], round((l["price_unit"] or 100) * FACTOR[k], 2))
                           for l in lines]}
            msg = EmailMessage()
            msg["From"] = f"{partner['name']} <{partner['email']}>"
            msg["To"] = BOT_EMAIL
            msg["Subject"] = f"Re: VAAHINI Pvt Ltd Order (Ref {r['name']})"
            msg.set_content("Dear Sir/Madam,\n\nPlease find our quotation attached.\n\n"
                            f"Regards,\n{partner['name']}")
            if KINDS[k] == "Excel":
                data, sub, name = (make_excel(q), "vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   f"Quotation_{r['name']}.xlsx")
            else:
                data, sub = (make_pdf(q) if KINDS[k] == "PDF" else make_scan(q)), "pdf"
                name = f"Quotation_{r['name']}.pdf"
            msg.add_attachment(data, maintype="application", subtype=sub, filename=name)
            smtp.send_message(msg)
            print(f"{r['name']} | {partner['name']} | {KINDS[k]} | {q['days']} days")
            for n, qty, price in q["lines"]:
                print(f"    {n}: Rs {price:.2f}")


if __name__ == "__main__":
    main()
