"""分段交付路由：导出凭条下载、交付批次、领用、补件、缺件回执和签收查询。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from app.services import delivery
from app.services.delivery import DeliveryError

router = APIRouter(prefix="/api/delivery", tags=["分段交付"])


def guarded(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except DeliveryError as error:
        raise HTTPException(
            status_code=400,
            detail={"ok": False, "code": error.code, "message": error.message},
        ) from error


@router.get("/summary")
def delivery_summary() -> dict[str, Any]:
    return delivery.summary()


@router.get("/tasks")
def delivery_tasks() -> dict[str, Any]:
    return delivery.summary()


@router.get("/tasks/{task_id}")
def delivery_task(task_id: int) -> dict[str, Any]:
    return guarded(delivery.task_detail, task_id)


@router.post("/tasks/{task_id}/export")
def export_task(task_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return guarded(delivery.export_task, task_id, payload)


@router.get("/documents/{doc_no}")
def document(doc_no: str) -> dict[str, Any]:
    return guarded(delivery.find_document, doc_no)


@router.get("/documents/{doc_no}/receipt")
def download_receipt(doc_no: str) -> Response:
    content, digest, filename = guarded(delivery.receipt_text, doc_no)
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{doc_no}.csv"',
            "X-Export-No": doc_no,
            "X-Receipt-Digest": digest,
            "X-Receipt-Filename": filename,
        },
    )


@router.post("/documents/{doc_no}/supplements")
def supplement(doc_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    return guarded(delivery.supplement_document, doc_no, payload)


@router.post("/documents/{doc_no}/claims")
def claim(doc_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    return guarded(delivery.claim_tool, doc_no, payload)


@router.post("/documents/{doc_no}/shortages")
def shortage(doc_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    return guarded(delivery.report_shortage, doc_no, payload)


@router.post("/documents/{doc_no}/restock")
def restock(doc_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    return guarded(delivery.restock_tool, doc_no, payload)


@router.post("/documents/{doc_no}/sign")
def sign(doc_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    merged = {**payload, "export_no": payload.get("export_no") or doc_no}
    return guarded(delivery.sign_receipt, merged)


@router.get("/documents/{doc_no}/signature")
def signature(doc_no: str) -> dict[str, Any]:
    return guarded(delivery.signed_document, doc_no)


@router.get("/documents/{doc_no}/segments/{segment}")
def segment_progress(
    doc_no: str,
    segment: str,
    claimant: str | None = Query(default=None),
) -> dict[str, Any]:
    ref: Any = int(segment) if segment.isdigit() else segment
    return guarded(delivery.segment_status, doc_no, ref, claimant)


@router.get("/documents/{doc_no}/tools/{tool}")
def tool_holder(
    doc_no: str,
    tool: str,
    claimant: str | None = Query(default=None),
) -> dict[str, Any]:
    ref: Any = int(tool) if tool.isdigit() else tool
    return guarded(delivery.tool_holders, doc_no, ref, claimant)


@router.get("/fireline")
def fireline_status() -> list[dict[str, Any]]:
    return delivery.fireline_view()


@router.get("/actions", response_model=list[str])
def delivery_actions() -> list[str]:
    return ["导出分段凭条", "补报实测长度", "登记领用", "缺件回执", "补件到货", "签收存档"]
