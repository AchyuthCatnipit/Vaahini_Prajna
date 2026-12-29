"""Quotation Analysis (Prajna): compare all supplier quotations of a request."""
import re
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..permissions import allow
from ..security import audit
from ..services import analysis as svc
from ..services import manual_quotes
from ..services.odoo_data import attachment_file

router = APIRouter(prefix="/api/analysis", tags=["analysis"], dependencies=[Depends(allow("analysis.view"))])


@router.get("")
def list_analyses():
    return svc.list_analyses()


@router.get("/files/{att_id}")
def quotation_file(att_id: int):
    found = attachment_file(att_id, ["purchase.order"])
    if not found:
        raise HTTPException(404, "Document not found")
    name, mimetype, content = found
    return Response(content=content, media_type=mimetype,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


SAFE_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]$")


class ManualLine(BaseModel):
    line_id: int
    unit_price: float | None = Field(None, gt=0, le=1e9, allow_inf_nan=False)     # empty = not quoted
    discount_percent: float = Field(0, ge=0, lt=100, allow_inf_nan=False)
    quoted_qty: float | None = Field(None, gt=0, le=1e9, allow_inf_nan=False)
    gst_percent: float | None = Field(None, ge=0, le=40, allow_inf_nan=False)
    delivery_days: int | None = Field(None, ge=1, le=365)
    available: bool = True
    specification: str = Field("", max_length=200)
    warranty: str = Field("", max_length=100)


class ManualQuote(BaseModel):
    lines: list[ManualLine] = Field(min_length=1, max_length=200)
    gst_included: bool
    source: Literal["Vendor's document", "Vendor's email", "Phone call", "Other"]
    note: str = Field("", max_length=200)
    supplier_gstin: str = Field("", max_length=20)
    payment_terms: str = Field("", max_length=100)
    freight: str = Field("", max_length=100)
    validity_days: int | None = Field(None, ge=1, le=365)


@router.get("/unread")
def unread():
    """Sent RFQs without a usable quotation."""
    return manual_quotes.list_unread()


@router.get("/unread/{rfq}/document")
def unread_document(rfq: str, name: str):
    path = manual_quotes.document(rfq, name)
    if not path:
        raise HTTPException(404, "Document not found")
    return FileResponse(path, media_type=SAFE_TYPES.get(path.suffix.lower(), "application/octet-stream"), filename=path.name)


@router.post("/unread/{rfq}")
def enter_quotation(rfq: str, body: ManualQuote, request: Request, user=Depends(allow("quotes.enter")),
                    db: Session = Depends(get_db)):
    priced = [l for l in body.lines if l.unit_price]
    if not priced:
        raise HTTPException(400, "Enter the price of at least one product")
    if any(not l.delivery_days for l in priced):
        raise HTTPException(400, "Enter the delivery days for every product with a price")
    gstin = re.sub(r"\s", "", body.supplier_gstin).upper()
    if gstin and not GSTIN_RE.match(gstin):
        raise HTTPException(400, "This GSTIN is not valid - check it or leave it empty")
    source = body.source + (f": {body.note.strip()}" if body.note.strip() else "")
    data = {"lines": [l.model_dump() for l in priced], "gst_included": body.gst_included, "supplier_gstin": gstin,
            "payment_terms": body.payment_terms, "freight": body.freight, "validity_days": body.validity_days}
    try:
        result = manual_quotes.save(rfq, data, user.full_name, source)
    except manual_quotes.BotBusy as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(db, user.email, "quotation.entered_by_hand",
          f"{rfq}: " + ", ".join(f"line {l.line_id} Rs {l.unit_price:g}" for l in priced) + f" ({source})"[:120],
          request.client.host if request.client else "")
    return result


def _checked(workflow):
    if not svc.store.WORKFLOW_RE.match(workflow):
        raise HTTPException(404, "Comparison not found")
    return workflow


@router.get("/{workflow}")
def one(workflow: str):
    data = svc.get_analysis(_checked(workflow))
    if not data:
        raise HTTPException(404, "Comparison not found")
    return data


@router.get("/{workflow}/report")
def report(workflow: str):
    path = svc.report_file(_checked(workflow))
    if not path:
        raise HTTPException(404, "Comparison not found")
    return FileResponse(path, media_type="application/pdf", filename=path.name)
