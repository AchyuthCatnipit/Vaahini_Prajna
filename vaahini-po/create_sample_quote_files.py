"""Demo vendors for Prajna: reply to every open RFQ with a scanned PDF, a PDF with GST-inclusive prices, or an Excel.

  python vaahini-po\\create_sample_quote_files.py
  python vaahini-po\\create_sample_quote_files.py --errors    (last vendor: cheapest, but wrong GSTIN, quantity and GST rate)
  python vaahini-po\\create_sample_quote_files.py --unreadable  (last vendor: a PDF without prices, to test entering it by hand)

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
KINDS = ["scanned PDF", "PDF", "Excel"]
GST_INCL = [False, True, False]      # the 2nd vendor quotes prices INCLUDING 18% GST
FACTOR = [0.96, 1.00, 1.04]
DAYS = [5, 3, 7]
WARRANTY = ["12 months", "6 months", "No warranty"]
SPEC = ["75 GSM, bright white, Brand: PaperOne", "70 GSM, Brand: EcoCopy", "75 GSM, Brand: JK Copier"]   # P001 only
GSTIN = {"Sri Lakshmi Traders": "29AABCS1429B1Z5", "Karnataka Industrial Supplies": "29AACCK2087P1ZQ",   # made up,
         "Mysore Packaging Co": "29AAECM3391D1Z2", "Chennai Steel & Fasteners": "33AAGCC4512R1Z8",       # same as
         "Pune Electricals Pvt Ltd": "27AAFCP6620H1Z4"}                             # base-data/set_vendor_gstin.py
WRONG_GSTIN = "29AAZCX9999Q1Z9"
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
    for name, qty, price, spec in q["lines"]:
        y -= 20
        c.drawString(50, y, name[:55])
        c.drawRightString(365, y, f"{qty:g}")
        c.drawRightString(450, y, f"{price:.2f}")
        c.drawRightString(545, y, f"{qty * price:,.2f}")
        if spec:
            y -= 14
            c.drawString(65, y, f"Specification: {spec}")
    y -= 35
    for t in terms(q):
        c.drawString(50, y, f"{t[0]}: {t[1]}")
        y -= 16
    c.save()
    return buf.getvalue()


def make_no_prices(q):
    """A letter without any price: the AI cannot read a quotation from it."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, 800, q["vendor"])
    c.setFont("Helvetica", 11)
    for i, text in enumerate((f"Your RFQ {q['rfq']}", "Thank you for your enquiry. We can supply the material.",
                              "Our sales person will tell you the rates on the phone.")):
        c.drawString(50, 760 - 20 * i, text)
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
    ws.append(["Item", "Qty", "Rate per unit (Rs)", "Amount (Rs)", "Specification"])
    for name, qty, price, spec in q["lines"]:
        ws.append([name, qty, price, round(qty * price, 2), spec])
    ws.append([])
    for t in terms(q):
        ws.append(list(t))
    ws.column_dimensions["A"].width = 45
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def terms(q):
    return [("GST", f"Prices are inclusive of {q['gst']}% GST" if q["incl"] else f"{q['gst']}% extra"), ("Delivery", f"{q['days']} days from PO date"), ("Warranty", q["warranty"]),
            ("Payment terms", q["payment"]), ("Freight", "Free delivery to Bengaluru"), ("Quotation valid for", "15 days")]


def main():
    errors, unreadable = "--errors" in sys.argv, "--unreadable" in sys.argv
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
            partner = odoo.read("res.partner", [r["partner_id"][0]], ["name", "email"])[0]
            if not partner["email"]:
                print(f"{r['name']}: skipped, {partner['name']} has no email in Odoo")
                continue
            lines = odoo.search_read("purchase.order.line", [["order_id", "=", r["id"]]],
                                     ["product_id", "product_qty", "price_unit"])
            bad = errors and i == len(rfqs) - 1
            gst = 12 if bad else 18
            q = {"rfq": r["name"], "vendor": partner["name"], "gst": gst, "incl": GST_INCL[k],
                 "gstin": WRONG_GSTIN if bad else GSTIN.get(partner["name"], "-"),
                 "days": DAYS[k], "warranty": WARRANTY[k], "payment": PAYMENT[k],
                 "lines": [(l["product_id"][1], l["product_qty"] * (0.8 if bad else 1),
                            round((l["price_unit"] or 100) * (0.85 if bad else FACTOR[k]) * (1 + gst / 100 if GST_INCL[k] else 1), 2),
                            SPEC[k] if l["product_id"][1].startswith("[P001]") else "")
                           for l in lines]}
            msg = EmailMessage()
            msg["From"] = f"{partner['name']} <{partner['email']}>"
            msg["To"] = BOT_EMAIL
            msg["Subject"] = f"Re: VAAHINI Pvt Ltd Order (Ref {r['name']})"
            msg.set_content("Dear Sir/Madam,\n\nPlease find our quotation attached.\n\n"
                            f"Regards,\n{partner['name']}")
            no_prices = unreadable and i == len(rfqs) - 1
            if no_prices:
                data, sub, name = make_no_prices(q), "pdf", f"Quotation_{r['name']}.pdf"
            elif KINDS[k] == "Excel":
                data, sub, name = (make_excel(q), "vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   f"Quotation_{r['name']}.xlsx")
            else:
                data, sub = (make_pdf(q) if KINDS[k] == "PDF" else make_scan(q)), "pdf"
                name = f"Quotation_{r['name']}.pdf"
            msg.add_attachment(data, maintype="application", subtype=sub, filename=name)
            smtp.send_message(msg)
            if no_prices:
                print(f"{r['name']} | {partner['name']} | PDF WITHOUT PRICES - enter this one by hand:")
            else:
                print(f"{r['name']} | {partner['name']} | {KINDS[k]} | {q['days']} days")
            for n, qty, price, spec in q["lines"]:
                real = f"Rs {price:.2f} incl. GST = Rs {price / (1 + gst / 100):.2f} without GST" if q["incl"] else f"Rs {price:.2f}"
                print(f"    {n}: qty {qty:g}, {real}" + (f" | {spec}" if spec else ""))
            print(f"    warranty: {q['warranty']} | payment: {q['payment']} | GSTIN {q['gstin']} | GST {gst}%")


if __name__ == "__main__":
    main()
