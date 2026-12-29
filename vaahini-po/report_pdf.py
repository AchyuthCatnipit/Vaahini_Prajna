"""Supplier comparison report as a PDF (Prajna step 6). Every figure comes from supplier_comparison.json."""
import json
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

GREEN, DARK, GREY, RED = (colors.HexColor(c) for c in ("#E4F4DC", "#1F3A1B", "#F3F4F2", "#B3261E"))
VENDORS_PER_TABLE = 4
SPEC = {"match": "Matches", "partial": "Partly matches", "mismatch": "Does NOT match", "not_stated": "Not stated",
        "no_requirement": "-", "not_checked": "Could not be checked"}

base = getSampleStyleSheet()
CELL = ParagraphStyle("cell", parent=base["Normal"], fontSize=8.5, leading=11)
BOLD = ParagraphStyle("bold", parent=CELL, fontName="Helvetica-Bold")
HEAD = ParagraphStyle("head", parent=BOLD, textColor=colors.white)
WARN = ParagraphStyle("warn", parent=CELL, textColor=RED)
BODY = ParagraphStyle("body", parent=base["Normal"], fontSize=10, leading=14)
H1 = ParagraphStyle("h1", parent=base["Title"], fontSize=18, leading=22, alignment=0, textColor=DARK, spaceAfter=2)
H2 = ParagraphStyle("h2", parent=base["Heading2"], fontSize=12.5, leading=16, textColor=DARK, spaceBefore=10, spaceAfter=4)


def _p(text, style=CELL):
    return Paragraph(escape(str(text if text not in (None, "") else "-")).replace("\n", "<br/>"), style)


def _rs(v):
    return f"Rs {v:,.2f}" if isinstance(v, (int, float)) else "-"


def _date(iso):
    return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d-%m-%Y") if iso else "-"


def _list(items):
    return _p("\n".join(f"- {x}" for x in items), WARN) if items else _p("None")


def _spec_cell(q):
    status = q.get("spec_status", "no_requirement")
    text = SPEC.get(status, status) + (f": {q['spec_note']}" if q.get("spec_note") else "")
    return _p(text, WARN if status == "mismatch" else CELL)


ROWS = [
    ("Unit price (without GST)", lambda q: _p(_rs(q["unit_price"]))),
    ("Total incl. GST", lambda q: _p(_rs(q["total_incl_gst"]), BOLD)),
    ("Arrives", lambda q: _p(_date(q["expected_date"]) + ("" if q["meets_deadline"] else " - LATE"),
                             CELL if q["meets_deadline"] else WARN)),
    ("Stock", lambda q: _p("In stock") if q["available"] else _p("OUT OF STOCK", WARN)),
    ("Specification offered", lambda q: _p(q.get("specification") or "Not stated")),
    ("Specification check", _spec_cell),
    ("Warranty", lambda q: _p(q.get("warranty") or "Not stated")),
    ("Payment terms", lambda q: _p(q.get("payment_terms") or "Not stated")),
    ("Freight", lambda q: _p(q.get("freight") or "Not stated")),
    ("Valid for", lambda q: _p(f"{q['validity_days']:g} days" if isinstance(q.get("validity_days"), (int, float))
                               else "Not stated")),
    ("Read by", lambda q: _p(f"Entered by hand: {q['entered_by']} ({q.get('entry_source') or '-'})" if q.get("entered_by")
                             else "AI")),
    ("Commercial deviations", lambda q: _list(q.get("deviations") or [])),
    ("Differs from ERP", lambda q: _list([c["text"] for c in q.get("checks") or [] if c["level"] == "problem"])),
]


def _table(quotes, chosen, width):
    label = 38 * mm
    col = (width - label) / max(len(quotes), 2)
    data = [[Paragraph("", HEAD)] + [_p(f"{q['vendor']}\n{q['rfq']}" + ("  -  RECOMMENDED" if q["vendor"] == chosen else ""), HEAD)
                              for q in quotes]]
    data += [[_p(name, BOLD)] + [cell(q) for q in quotes] for name, cell in ROWS]
    style = [("BACKGROUND", (0, 0), (-1, 0), DARK), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C5CCC2")),
             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 1), (0, -1), GREY),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    style += [("BACKGROUND", (i, 1), (i, -1), GREEN) for i, q in enumerate(quotes, 1) if q["vendor"] == chosen]
    return Table(data, colWidths=[label] + [col] * len(quotes), style=TableStyle(style), repeatRows=1, hAlign="LEFT")


def build_report_pdf(folder, name, data=None):
    """Read <folder>/supplier_comparison.json (or use data) and write <folder>/reports/<name>.pdf. Returns the path."""
    folder = Path(folder)
    data = data or json.loads((folder / "supplier_comparison.json").read_text(encoding="utf-8"))
    out = folder / "reports" / f"{name}.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(out), pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm, title="Supplier Comparison Report", author="VAAHINI")
    chosen = {s["product_code"]: s for s in data["selection"]}
    story = [Paragraph("Supplier Comparison Report", H1),
             _p(f"Workflow {name.replace('Supplier_Comparison_', '')} | created {datetime.now():%d-%m-%Y %H:%M} | "
                "prices, totals and dates are taken from the ERP"), Spacer(1, 6)]
    if data.get("summary"):
        story += [_p(data["summary"], BODY)]
    for p in data["comparison"]:
        s = chosen[p["product_code"]]
        asked = p.get("requirement") or {}
        need = "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in asked.items() if v) or "no special requirements"
        quotes = sorted(p["quotes"], key=lambda q: (q["vendor"] != s["vendor"], q["total_incl_gst"]))
        tables = [_table(quotes[i:i + VENDORS_PER_TABLE], s["vendor"], doc.width)
                  for i in range(0, len(quotes), VENDORS_PER_TABLE)]
        due = f", required by {_date(p['required_by'])}" if p.get("required_by") else ""
        block = [Paragraph(escape(f"{p['product']} - quantity {p['qty']:g}{due}"), H2),
                 _p(f"Asked for: {need}", BODY), Spacer(1, 4), tables[0]]
        story.append(KeepTogether(block))
        for t in tables[1:]:
            story += [Spacer(1, 6), t]
        if p.get("no_reply"):
            story += [Spacer(1, 4), _p(f"No quotation from: {', '.join(p['no_reply'])}", BODY)]
        story += [Spacer(1, 5), _p(f"Recommended: {s['vendor']} ({s['rfq']}), {_rs(s['total_incl_gst'])} incl. GST. {s['reason']}",
                                   ParagraphStyle("rec", parent=BODY, fontName="Helvetica-Bold"))]
    story += [Paragraph(f"Total of the recommended selection incl. GST: {_rs(data['grand_total'])}", H2)]
    for title, items in (("Risks to watch", data.get("risks")), ("Automated checks", data.get("warnings"))):
        if items:
            story += [KeepTogether([Paragraph(title, H2)] + [_p(f"- {x}", BODY) for x in items])]
    story += [Spacer(1, 8), _p("This is a recommendation only. The supplier is selected and the PO is confirmed after "
                               "approval in the VAAHINI portal.")]

    def footer(canvas, d):
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(d.pagesize[0] - 14 * mm, 8 * mm, f"Page {d.page}")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return str(out)
