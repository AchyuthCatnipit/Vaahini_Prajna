"""Vendors, products and vendor prices - so nobody has to open Odoo to maintain them."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ..db import get_db
from ..permissions import allow
from ..security import audit
from ..services import master_data as svc

router = APIRouter(prefix="/api/master", tags=["master data"], dependencies=[Depends(allow("master.edit"))])
EDIT = Depends(allow("master.edit"))
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]$")
NUMBER = {"ge": 0, "le": 1e9, "allow_inf_nan": False}


def _one_line(v):
    return re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else v


class Vendor(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=120)
    phone: str = Field("", max_length=30)
    street: str = Field("", max_length=150)
    city: str = Field("", max_length=60)
    zip: str = Field("", max_length=10)
    state_id: int
    gstin: str = Field("", max_length=20)

    _clean = field_validator("name", "email", "phone", "street", "city", "zip", mode="before")(_one_line)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if not EMAIL_RE.match(v):
            raise ValueError("is not a valid email address")
        return v

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v):
        v = re.sub(r"\s", "", v).upper()
        if v and not GSTIN_RE.match(v):
            raise ValueError("is not a valid GSTIN")
        return v

    @field_validator("zip")
    @classmethod
    def _zip(cls, v):
        if v and not re.fullmatch(r"[1-9]\d{5}", v):
            raise ValueError("must have 6 digits")
        return v


class Product(BaseModel):
    code: str = Field("", max_length=20)          # only used for a new product
    name: str = Field(min_length=2, max_length=120)
    uom_id: int
    gst_rate: float
    min_qty: float = Field(0, **NUMBER)
    max_qty: float = Field(0, **NUMBER)
    cost: float = Field(0, **NUMBER)              # only used for a new product

    _clean = field_validator("code", "name", mode="before")(_one_line)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        if "[" in v or "]" in v:
            raise ValueError("must not contain [ or ]")      # the bots read the code from "[P001] Name"
        return v


class Price(BaseModel):
    vendor_id: int | None = None                  # only used for a new price
    product_id: int | None = None
    price: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    lead_days: int = Field(ge=0, le=365)
    min_qty: float = Field(1, **NUMBER)


class Active(BaseModel):
    active: bool


def _run(fn, *args):
    try:
        return fn(*args)
    except svc.Refused as e:
        raise HTTPException(409, str(e))


def _log(db, user, request, action, text):
    audit(db, user.email, action, text[:1000], request.client.host if request.client else "")


@router.get("/options")
def options():
    return svc.options()


@router.get("/archived")
def archived():
    return svc.archived()


@router.get("/vendors/{vid}")
def vendor(vid: int):
    return _run(svc.get_vendor, vid)


@router.post("/vendors")
def add_vendor(body: Vendor, request: Request, user=EDIT, db: Session = Depends(get_db)):
    vid, text = _run(svc.save_vendor, None, body.model_dump())
    _log(db, user, request, "vendor.added", text)
    return {"id": vid}


@router.put("/vendors/{vid}")
def change_vendor(vid: int, body: Vendor, request: Request, user=EDIT, db: Session = Depends(get_db)):
    _, text = _run(svc.save_vendor, vid, body.model_dump())
    _log(db, user, request, "vendor.changed", text)
    return {"id": vid}


@router.post("/vendors/{vid}/active")
def vendor_active(vid: int, body: Active, request: Request, user=EDIT, db: Session = Depends(get_db)):
    name = _run(svc.set_vendor_active, vid, body.active)
    _log(db, user, request, "vendor.restored" if body.active else "vendor.archived", name)
    return {"id": vid}


@router.get("/products/{pid}")
def product(pid: int):
    return _run(svc.get_product, pid)


def _levels(body):
    if body.max_qty < body.min_qty:
        raise HTTPException(400, "Maximum stock must not be lower than minimum stock")


@router.post("/products")
def add_product(body: Product, request: Request, user=EDIT, db: Session = Depends(get_db)):
    body.code = body.code.upper()
    if not re.fullmatch(r"[A-Z0-9_]{2,20}", body.code):       # the bots and pages read it from "[P001] Name"
        raise HTTPException(400, "The product code needs 2 to 20 letters or digits, without spaces")
    _levels(body)
    pid, text, warning = _run(svc.save_product, None, body.model_dump())
    _log(db, user, request, "product.added", text)
    return {"id": pid, "warning": warning}


@router.put("/products/{pid}")
def change_product(pid: int, body: Product, request: Request, user=EDIT, db: Session = Depends(get_db)):
    _levels(body)
    _, text, warning = _run(svc.save_product, pid, body.model_dump())
    _log(db, user, request, "product.changed", text)
    return {"id": pid, "warning": warning}


@router.post("/products/{pid}/active")
def product_active(pid: int, body: Active, request: Request, user=EDIT, db: Session = Depends(get_db)):
    name = _run(svc.set_product_active, pid, body.active)
    _log(db, user, request, "product.restored" if body.active else "product.archived", name)
    return {"id": pid}


@router.post("/prices")
def add_price(body: Price, request: Request, user=EDIT, db: Session = Depends(get_db)):
    if not body.vendor_id or not body.product_id:
        raise HTTPException(400, "Choose a vendor and a product")
    _log(db, user, request, "price.added", _run(svc.save_price, None, body.model_dump()))
    return {"ok": True}


@router.put("/prices/{price_id}")
def change_price(price_id: int, body: Price, request: Request, user=EDIT, db: Session = Depends(get_db)):
    _log(db, user, request, "price.changed", _run(svc.save_price, price_id, body.model_dump()))
    return {"ok": True}


@router.delete("/prices/{price_id}")
def remove_price(price_id: int, request: Request, user=EDIT, db: Session = Depends(get_db)):
    _log(db, user, request, "price.removed", _run(svc.delete_price, price_id))
    return {"ok": True}
