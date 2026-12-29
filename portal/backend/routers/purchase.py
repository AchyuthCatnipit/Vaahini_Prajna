from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..permissions import allow, can
from ..security import audit
from ..services import cancel_orders, odoo_data
from ..services import match as po_match

router = APIRouter(prefix="/api/purchase", tags=["purchase"],
                   dependencies=[Depends(allow("purchase.view"))])


@router.get("/orders")
def orders(state: str | None = None, search: str | None = None):
    """state: rfq | po | cancel (empty = all)"""
    return odoo_data.list_orders(state, search)


@router.get("/orders/{po_id}")
def order(po_id: int):
    data = odoo_data.order_detail(po_id)
    if not data:
        raise HTTPException(404, "Purchase order not found")
    return data


class Cancel(BaseModel):
    reason: str = Field(max_length=300)
    inform_vendor: bool = True


@router.post("/orders/{po_id}/cancel")
def cancel_order(po_id: int, body: Cancel, request: Request, user=Depends(allow("rfq.cancel")), db: Session = Depends(get_db)):
    reason = body.reason.strip()
    if len(reason) < 3:
        raise HTTPException(400, "Please give a reason")
    try:
        result = cancel_orders.cancel(po_id, reason, user.full_name, body.inform_vendor, can(user, "po.cancel"))
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except cancel_orders.NotAllowed as e:
        raise HTTPException(409, str(e))
    audit(db, user.email, "po.cancelled" if result["was_po"] else "rfq.cancelled", f"{result['reference']}: {reason}",
          request.client.host if request.client else "")
    return result


@router.get("/vendors")
def vendors():
    return odoo_data.vendors()



@router.get("/match")
def match():
    return po_match.match()