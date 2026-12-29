"""Quotation Analysis (Prajna): compare all supplier quotations of a request."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response

from ..permissions import allow
from ..services import analysis as svc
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
