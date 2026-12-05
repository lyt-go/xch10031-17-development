"""分段交付服务：按批准区段导出、补报、领用、缺件回执和签收存档。

核心约束：
- 一份文件只装本任务本次批准交付的区段，跨火点同名区段不混单；
- 导出号首次生成后内容封存，带相同幂等键重试返回同一份内容；
- 已签出的工具不可重新分配；A段旧签领挂在A段办理号下，B段补报挂在B段；
- 共用工具只有一件实物，先领者保管，另一段只能查看进度或走协调。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from app.delivery_format import fingerprint, receipt_csv, receipt_digest, receipt_snapshot
from app.store import store

TASKS = "delivery_tasks"
HANDLINGS = "delivery_handlings"
SEGMENTS = "delivery_segments"
TOOLS = "delivery_tools"
DOCS = "delivery_docs"
CLAIMS = "delivery_claims"
SHORTAGES = "delivery_shortages"
SIGNATURES = "delivery_signatures"
REQUESTS = "delivery_requests"
EQUIPMENT = "equipment_use"
FIRELINE = "fireline_build"

LOCKED_TOOL_STATUS = ("已签出", "领用中")
CLAIMABLE_TOOL_STATUS = ("待领用", "缺件待补", "部分签出")


class DeliveryError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _as_qty(value: Any, default: int = 1) -> int:
    if value is None or value == "" or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise DeliveryError("qty_invalid", "数量必须是整数") from None


def _business_now() -> str:
    # 与示例数据的业务日期保持同一时间轴，新操作不会跳到当前自然日。
    return "2026-09-03 " + datetime.now().strftime("%H:%M")


def _fingerprint(payload: Any) -> str:
    return fingerprint(payload)


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _normalize_fire_point(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def _find(rows, **fields):
    return next(
        (row for row in rows if all(row.get(k) == v for k, v in fields.items())), None
    )


def _task(task_id: int) -> dict[str, Any]:
    task = _find(store.rows(TASKS), id=task_id)
    if task is None:
        raise DeliveryError("task_not_found", f"保障任务 {task_id} 不存在")
    return task


def _segments_of(task: dict[str, Any]) -> list[dict[str, Any]]:
    ids = task.get("segment_ids", [])
    return sorted(
        [s for s in store.rows(SEGMENTS) if s.get("id") in ids and s.get("task_id") == task["id"]],
        key=lambda row: row["id"],
    )


def _tools_of(task: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(
        [t for t in store.rows(TOOLS) if t.get("task_id") == task["id"]],
        key=lambda row: row["id"],
    )


def _tools_for_segment(task_tools: list[dict[str, Any]], segment_id: int) -> list[dict[str, Any]]:
    """本段清单，加上本段作为共用使用方的那件工具。"""
    return [
        t for t in task_tools
        if t.get("segment_id") == segment_id
        or (t.get("shared") and t.get("shared_with_segment_id") == segment_id)
    ]


def _handling_of(segment: dict[str, Any]) -> dict[str, Any] | None:
    return _find(store.rows(HANDLINGS), handling_no=segment.get("handling_no"))


def _doc(doc_no: str) -> dict[str, Any]:
    doc = _find(store.rows(DOCS), doc_no=doc_no)
    if doc is None:
        raise DeliveryError("doc_not_found", f"导出凭条 {doc_no} 不存在")
    return doc


def _holder_of(tool: dict[str, Any], claims: list[dict[str, Any]] | None = None) -> str:
    claims = claims if claims is not None else store.rows(CLAIMS)
    signed = [c for c in claims if c.get("tool_id") == tool["id"] and c.get("status") == "已签出"]
    if signed:
        return str(signed[-1].get("custodian") or signed[-1].get("claimant") or "")
    return str(tool.get("custodian") or "")


def _claim_block_reason(claimant: str, tool: dict[str, Any]) -> str:
    """谁能新增实际领用：已签出的份额锁死，共用实物只有一件。"""
    required = int(tool.get("required_qty") or 0)
    claimed = int(tool.get("claimed_qty") or 0)
    holder = _holder_of(tool)
    if tool.get("shared") and claimed > 0:
        # 共用工具只发一件实物，不论份额余量，先领者保管。
        return f"共用工具「{tool['tool_name']}」已由{holder or '他人'}签出，一件实物先领者保管，不可重新分配"
    if claimed >= required:
        suffix = f"（与{tool['shared_with']}共用，一件实物先领者保管）" if tool.get("shared") else ""
        return f"该工具已由{holder or '已签领人'}签出{suffix}，不可重新分配"
    if _available_qty(tool) <= 0:
        return f"该工具只剩缺件份额，补件到货前不能发放"
    if claimed > 0 and claimant and holder and claimant != holder:
        return f"该工具已由{holder}签出部分份额，不可转给{claimant}重新分配"
    if tool.get("status") not in CLAIMABLE_TOOL_STATUS:
        return f"工具当前状态为{tool.get('status')}，暂不可领用"
    if tool.get("shared"):
        custodian = str(tool.get("custodian") or "")
        if custodian and "库" not in custodian and custodian != claimant:
            return f"共用工具由{custodian}保管，需先协调再领用"
    return ""


def _segment_status(segment: dict[str, Any], tools: list[dict[str, Any]]) -> str:
    segment_tools = _tools_for_segment(tools, segment["id"])
    if not segment_tools:
        return segment.get("status", "待领用")
    if any(int(t.get("shortage_qty") or 0) for t in segment_tools):
        return "缺件待补"
    if all(int(t.get("claimed_qty") or 0) >= int(t.get("required_qty") or 0) for t in segment_tools):
        return "已领完"
    if any(int(t.get("claimed_qty") or 0) > 0 for t in segment_tools):
        return "部分领用"
    return "待领用"


def _decorate_segment(segment: dict[str, Any], tools: list[dict[str, Any]]) -> dict[str, Any]:
    result = dict(segment)
    segment_tools = _tools_for_segment(tools, segment["id"])
    result["status"] = _segment_status(segment, tools)
    result["tool_count"] = len(segment_tools)
    result["shared_tool_ids"] = [t["id"] for t in segment_tools if t.get("shared")]
    handling = _handling_of(segment)
    if handling:
        result["handling"] = handling
    return result


def _available_qty(tool: dict[str, Any]) -> int:
    """可领份额 = 需求 - 已签 - 已回执缺件，缺件到货前不重复计入。"""
    return max(
        0,
        int(tool.get("required_qty") or 0)
        - int(tool.get("claimed_qty") or 0)
        - int(tool.get("shortage_qty") or 0),
    )


def _decorate_tool(tool: dict[str, Any]) -> dict[str, Any]:
    result = dict(tool)
    result["remaining_qty"] = _available_qty(tool)
    claims = [c for c in store.rows(CLAIMS) if c.get("tool_id") == tool["id"]]
    result["claims"] = claims
    result["holder"] = _holder_of(tool, claims)
    return result


# ------------------------------------------------------------------ 幂等


def _begin_request(scope: str, payload: dict[str, Any], key: str | None) -> dict[str, Any] | None:
    """在业务写入前检查幂等键：同键同内容→回放旧凭号；同键异内容→拒绝。"""
    if not key:
        return None
    requests = store.rows(REQUESTS)
    fingerprint = _fingerprint(payload)
    existing = _find(requests, key=key)
    if existing:
        if existing.get("fingerprint") != fingerprint:
            raise DeliveryError(
                "idempotency_conflict",
                f"幂等键 {key} 已用于另一份内容，不能让同一操作指向两份结果",
            )
        return existing
    row = {
        "id": _next_id(requests),
        "scope": scope,
        "ref": "",
        "key": key,
        "fingerprint": fingerprint,
        "created_at": _business_now(),
    }
    requests.append(row)
    return row


def _finish_request(row: dict[str, Any] | None, ref: str) -> None:
    if row is not None:
        row["ref"] = ref


def _replay(row: dict[str, Any] | None) -> str | None:
    if row is not None and row.get("ref"):
        return str(row["ref"])
    return None


# ------------------------------------------------------------- 导出 / 补报


def export_task(task_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """只为本次批准交付的区段出凭条；中断重试用原幂等键拿回原导出号。"""
    key = payload.get("idempotency_key")
    with store.edit_many(TASKS, SEGMENTS, TOOLS, DOCS, REQUESTS, EQUIPMENT, FIRELINE):
        task = _task(task_id)
        request_row = _begin_request(
            "export",
            {"scope": "export", "task_id": task_id,
             "segment_ids": sorted(int(v) for v in (payload.get("segment_ids") or [s["id"] for s in _segments_of(task)]))},
            key,
        )
        replay_no = _replay(request_row)
        if replay_no:
            return _export_payload(_doc(replay_no), replay=True)

        segments = _segments_of(task)
        if payload.get("segment_ids"):
            try:
                requested = {int(value) for value in payload["segment_ids"]}
            except (TypeError, ValueError):
                raise DeliveryError("segment_ids_invalid", "区段编号必须是整数") from None
            unknown = requested - {s["id"] for s in segments}
            if unknown:
                raise DeliveryError(
                    "segment_not_in_task",
                    f"区段 {sorted(unknown)} 不属于保障任务 {task['task_no']} 本次批准交付范围",
                )
            segments = [s for s in segments if s["id"] in requested]
        if not segments:
            raise DeliveryError("no_segment", "该保障任务没有可交付的区段")
        fires = {_normalize_fire_point(s.get("fire_point")) for s in segments}
        if len(fires) > 1 or fires != {_normalize_fire_point(task["fire_point"])}:
            raise DeliveryError(
                "mixed_fire_points",
                "一份文件只装本任务同一火点的区段，跨火点同名区段不能混到同一保障任务",
            )

        for segment in segments:
            if not segment.get("approved"):
                raise DeliveryError(
                    "segment_not_approved",
                    f"区段「{segment['segment_name']}」尚未批准交付，不能放进本次文件",
                )
            if segment.get("export_no") and segment["export_no"] != task.get("export_no"):
                raise DeliveryError(
                    "segment_delivered_elsewhere",
                    f"区段「{segment['segment_name']}」已挂在导出号 {segment['export_no']}，"
                    "同一区段不能重复生成可领装备",
                )

        suffix = task["task_no"].split("-")[-1]
        export_index = len([d for d in store.rows(DOCS) if d.get("task_id") == task_id and d.get("kind") == "export"]) + 1
        batch_no = task.get("batch_no") or f"BATCH-{suffix}"
        doc_no = task.get("export_no") or f"EXP-{suffix}-{export_index:02d}"
        pending = _find(store.rows(DOCS), task_id=task_id, kind="export")
        if pending is not None:
            # 该任务已有导出号；没有原幂等键就要求按导出号重新下载，避免生成第二份内容。
            raise DeliveryError(
                "export_exists",
                f"保障任务 {task['task_no']} 已有导出号 {pending['doc_no']}；"
                "重新下载请按该导出号，断线重试请沿用原幂等键",
            )
        doc = {
            "id": _next_id(store.rows(DOCS)),
            "doc_no": doc_no,
            "kind": "export",
            "parent_export_no": "",
            "batch_export_no": doc_no,
            "task_id": task["id"],
            "task_no": task["task_no"],
            "batch_no": batch_no,
            "fire_point": task["fire_point"],
            "fire_point_key": task.get("fire_point_key"),
            "applicant": task.get("applicant"),
            "segment_ids": [s["id"] for s in segments],
            "tool_ids": [],
            "created_at": _business_now(),
            "idempotency_key": key or "",
        }
        tools = _tools_of(task)
        tools = [t for t in tools if t.get("segment_id") in {s["id"] for s in segments}]
        doc["tool_ids"] = [t["id"] for t in tools]
        content, digest = _render(doc_no, task, segments, tools)
        doc["content"] = content
        doc["digest"] = digest
        store.rows(DOCS).append(doc)
        _finish_request(request_row, doc_no)

        task["export_no"] = doc_no
        task["batch_no"] = batch_no
        task["status"] = "已导出"
        task["exported_segment_ids"] = [s["id"] for s in segments]
        for tool in tools:
            tool["batch_no"] = batch_no
        for segment in segments:
            segment["export_no"] = doc_no
            segment["batch_no"] = batch_no
            segment["status"] = _segment_status(segment, store.rows(TOOLS))
            _link_export_to_fireline(segment, doc_no)
        return _export_payload(doc, replay=False)


def supplement_document(parent_export_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    """导出断开后的补报：补实测长度、新增共用工具，仍挂在同一交付批次。"""
    raw_segments = payload.get("segments") or []
    raw_tools = payload.get("tools") or []
    if not raw_segments and not raw_tools:
        raise DeliveryError("empty_supplement", "补报至少要有实测长度或新增工具")
    key = payload.get("idempotency_key")
    with store.edit_many(TASKS, SEGMENTS, TOOLS, DOCS, REQUESTS):
        parent = _doc(parent_export_no)
        if parent.get("kind") != "export":
            raise DeliveryError("not_export_doc", "补报必须挂在一张导出凭条上")
        task = _task(parent["task_id"])
        request_row = _begin_request(
            "supplement",
            {"scope": "supplement", "parent": parent_export_no,
             "segments": raw_segments, "tools": raw_tools},
            key,
        )
        replay_no = _replay(request_row)
        if replay_no:
            return {"ok": True, "replay": True, **_doc_payload(_doc(replay_no))}

        task_segments = _segments_of(task)
        by_id = {s["id"]: s for s in task_segments}
        touched: list[dict[str, Any]] = []
        added_tool_ids: list[int] = []
        for item in raw_segments:
            segment_id = item.get("segment_id") or item.get("id")
            try:
                segment = by_id.get(int(segment_id)) if segment_id is not None else None
            except (TypeError, ValueError):
                segment = None
            if segment is None:
                raise DeliveryError("segment_not_in_task", f"区段 {segment_id} 不属于保障任务 {task['task_no']}")
            if _normalize_fire_point(segment.get("fire_point")) != _normalize_fire_point(task["fire_point"]):
                raise DeliveryError("mixed_fire_points", "补报区段属于另一个火点，不能挂到本保障任务")
            length = item.get("measured_length")
            if length is None:
                raise DeliveryError("length_required", f"区段「{segment['segment_name']}」必须补报实测长度")
            try:
                length = int(length)
            except (TypeError, ValueError):
                raise DeliveryError("length_invalid", "实测长度必须是米数") from None
            if length <= 0:
                raise DeliveryError("length_invalid", "实测长度必须大于 0")
            segment["measured_length"] = length
            segment["source"] = "补报"
            segment["export_no"] = parent_export_no
            segment["batch_no"] = task["batch_no"]
            if item.get("note"):
                segment["note"] = item["note"]
            touched.append(segment)

        for item in raw_tools:
            segment_id = item.get("segment_id") or item.get("for_segment_id")
            try:
                segment = by_id.get(int(segment_id)) if segment_id is not None else None
            except (TypeError, ValueError):
                segment = None
            if segment is None:
                if item.get("segment_name"):
                    raise DeliveryError("segment_not_in_task", f"工具目标区段 {item.get('segment_name')} 不属于本保障任务")
                raise DeliveryError("segment_not_in_task", f"工具目标区段 {segment_id} 不属于本保障任务")
            if _normalize_fire_point(segment.get("fire_point")) != _normalize_fire_point(task["fire_point"]):
                raise DeliveryError("mixed_fire_points", "新增工具所在区段属于另一个火点")
            name = str(item.get("tool_name") or "").strip()
            if not name:
                raise DeliveryError("tool_name_required", "新增工具必须填写工具名称")
            try:
                required = int(item.get("required_qty") or 1)
            except (TypeError, ValueError):
                raise DeliveryError("tool_qty_invalid", "工具需求数量必须是正整数") from None
            if required <= 0:
                raise DeliveryError("tool_qty_invalid", "工具需求数量必须是正整数")
            shared_name = str(item.get("shared_with") or "").strip()
            shared_segment = _find(task_segments, segment_name=shared_name) if shared_name else None
            if shared_name and shared_segment is None:
                raise DeliveryError(
                    "shared_segment_not_found",
                    f"共用区段「{shared_name}」不在本保障任务内，不能声明与它共用",
                )
            if _find(store.rows(TOOLS), task_id=task["id"], tool_name=name):
                raise DeliveryError(
                    "duplicate_tool",
                    f"工具「{name}」已在本保障任务清单中，请直接在原行发起领用或补件",
                )
            if shared_segment is not None and shared_segment["id"] == segment["id"]:
                raise DeliveryError("shared_same_segment", "共用工具必须跨区段，不能与所在区段自己共用")
            tool = {
                "id": _next_id(store.rows(TOOLS)),
                "export_no": parent_export_no,
                "batch_no": task["batch_no"],
                "task_id": task["id"],
                "segment_id": segment["id"],
                "segment_name": segment["segment_name"],
                "tool_name": name,
                "equipment_type": item.get("equipment_type") or name,
                "required_qty": required,
                "claimed_qty": 0,
                "shortage_qty": 0,
                "shared": bool(shared_segment),
                "shared_with": shared_segment["segment_name"] if shared_segment else "",
                "shared_with_segment_id": shared_segment["id"] if shared_segment else None,
                "custodian": item.get("custodian") or segment.get("custodian"),
                "status": "待领用",
                "note": item.get("note") or (
                    f"与{shared_segment['segment_name']}共用，一件实物只发一次" if shared_segment else "补报新增"
                ),
            }
            store.rows(TOOLS).append(tool)
            added_tool_ids.append(tool["id"])
            if segment not in touched:
                touched.append(segment)

        supplement_index = len([
            d for d in store.rows(DOCS) if d.get("parent_export_no") == parent_export_no
        ]) + 1
        doc_no = f"SUP-{parent_export_no}-{supplement_index:02d}"
        doc = {
            "id": _next_id(store.rows(DOCS)),
            "doc_no": doc_no,
            "kind": "supplement",
            "parent_export_no": parent_export_no,
            "batch_export_no": parent_export_no,
            "task_id": task["id"],
            "task_no": task["task_no"],
            "batch_no": task["batch_no"],
            "fire_point": task["fire_point"],
            "fire_point_key": task.get("fire_point_key"),
            "applicant": payload.get("applicant") or task.get("applicant"),
            "segment_ids": [s["id"] for s in touched],
            "created_at": _business_now(),
            "idempotency_key": key or "",
        }
        task_tools = _tools_of(task)
        if added_tool_ids:
            # 补报了新增工具：文件只列本次新增项，不重复原有清单。
            docs_tools = [t for t in task_tools if t["id"] in added_tool_ids]
        else:
            # 只补长度：保留该段的工具行，让实测长度有承载行。
            docs_tools = [t for t in task_tools if t.get("segment_id") in {s["id"] for s in touched}]
        doc["tool_ids"] = [t["id"] for t in docs_tools]
        content, digest = _render(doc_no, task, touched, docs_tools)
        doc["content"] = content
        doc["digest"] = digest
        store.rows(DOCS).append(doc)
        _finish_request(request_row, doc_no)

        task["status"] = "补报中"
        task.setdefault("batch_no", task.get("batch_no") or parent.get("batch_no", ""))
        for segment in touched:
            segment["status"] = _segment_status(segment, store.rows(TOOLS))
        return {"ok": True, "replay": False, **_doc_payload(doc)}


def _render(
    doc_no: str,
    task: dict[str, Any],
    segments: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> tuple[str, str]:
    batch = {"export_no": doc_no, "batch_no": task["batch_no"]}
    content = receipt_csv(batch, segments, tools)
    return content, receipt_digest(content)


def _export_payload(doc: dict[str, Any], replay: bool) -> dict[str, Any]:
    task = _task(doc["task_id"])
    segments = [s for s in _segments_of(task) if s["id"] in doc.get("segment_ids", [])]
    task_tools = _tools_of(task)
    doc_tools = [t for t in task_tools if t["id"] in doc.get("tool_ids", [])]
    return {
        "ok": True,
        "replay": replay,
        "doc": {
            "doc_no": doc["doc_no"],
            "kind": doc["kind"],
            "batch_export_no": doc.get("batch_export_no") or doc["doc_no"],
            "task_no": doc["task_no"],
            "batch_no": doc["batch_no"],
            "fire_point": doc["fire_point"],
            "created_at": doc.get("created_at"),
            "segment_ids": doc.get("segment_ids", []),
            "segments": [_decorate_segment(s, task_tools) for s in segments],
            "tools": [_decorate_tool(t) for t in doc_tools],
            "content": doc.get("content"),
            "digest": doc.get("digest"),
        },
        "receipt_url": f"/api/delivery/documents/{doc['doc_no']}/receipt",
    }


def _doc_payload(doc: dict[str, Any]) -> dict[str, Any]:
    task = _task(doc["task_id"])
    segments = [s for s in _segments_of(task) if s["id"] in doc.get("segment_ids", [])]
    task_tools = _tools_of(task)
    doc_tools = [t for t in task_tools if t["id"] in doc.get("tool_ids", [])]
    return {
        "doc": {
            "doc_no": doc["doc_no"],
            "kind": doc["kind"],
            "parent_export_no": doc.get("parent_export_no"),
            "batch_export_no": doc.get("batch_export_no") or doc.get("parent_export_no"),
            "task_no": doc["task_no"],
            "batch_no": doc["batch_no"],
            "fire_point": doc["fire_point"],
            "created_at": doc.get("created_at"),
            "segment_ids": doc.get("segment_ids", []),
            "segments": [_decorate_segment(s, task_tools) for s in segments],
            "tools": [_decorate_tool(t) for t in doc_tools],
            "content": doc.get("content"),
            "digest": doc.get("digest"),
        },
        "receipt_url": f"/api/delivery/documents/{doc['doc_no']}/receipt",
    }


def find_document(doc_no: str) -> dict[str, Any]:
    return _doc_payload(_doc(doc_no))


def receipt_text(doc_no: str) -> tuple[str, str, str]:
    doc = _doc(doc_no)
    content = doc.get("content")
    if not content:
        raise DeliveryError("doc_empty", f"导出凭条 {doc_no} 没有可下载内容")
    return content, str(doc.get("digest") or ""), f"{doc['doc_no']}-{doc['batch_no']}.csv"


# ------------------------------------------------------------- 领用 / 补件


def claim_tool(export_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    """按区段导出的待补工具清单登记领用；A段签领和B段补报各挂各自办理号。"""
    segment_ref = payload.get("for_segment") or payload.get("segment_name")
    tool_ref = payload.get("tool") or payload.get("tool_id") or payload.get("tool_name")
    claimant = str(payload.get("claimant") or payload.get("custodian") or "").strip()
    if not segment_ref or not tool_ref:
        raise DeliveryError("target_required", "必须指定领取区段和工具")
    if not claimant:
        raise DeliveryError("claimant_required", "必须填写领用人")
    key = payload.get("idempotency_key")
    payload_fp = {"scope": "claim", "export_no": export_no, "segment": segment_ref,
                  "tool": tool_ref, "claimant": claimant, "qty": _as_qty(payload.get("qty"))}
    with store.edit_many(TASKS, SEGMENTS, TOOLS, DOCS, CLAIMS, SHORTAGES,
                         REQUESTS, EQUIPMENT, FIRELINE):
        doc = _doc(export_no)
        task = _task(doc["task_id"])
        request_row = _begin_request("claim", payload_fp, key)
        replay_no = _replay(request_row)
        if replay_no:
            return {"ok": True, "replay": True, "claim": _find(store.rows(CLAIMS), claim_no=replay_no)}

        segment = _resolve_segment(task, segment_ref)
        tool = _resolve_tool(task, segment, tool_ref)
        if _normalize_fire_point(segment.get("fire_point")) != _normalize_fire_point(task["fire_point"]):
            raise DeliveryError("mixed_fire_points", "领取区段属于另一个火点")
        reason = _claim_block_reason(claimant, tool)
        if reason:
            raise DeliveryError("claim_blocked", reason)
        qty = _as_qty(payload.get("qty"))
        if qty <= 0:
            raise DeliveryError("qty_invalid", "领用数量必须大于 0")
        remaining = _available_qty(tool)
        if qty > remaining:
            raise DeliveryError("qty_exceeds", f"该工具只剩 {remaining} 件可领（缺件份额到货前不发放）")

        claim_no = f"CLM-{task['task_no'].split('-')[-1]}-{len(store.rows(CLAIMS)) + 1:02d}"
        claim = {
            "id": _next_id(store.rows(CLAIMS)),
            "claim_no": claim_no,
            "export_no": export_no,
            "batch_no": task["batch_no"],
            "segment_id": segment["id"],
            "segment_name": segment["segment_name"],
            "handling_no": segment["handling_no"],
            "tool_id": tool["id"],
            "tool_name": tool["tool_name"],
            "qty": qty,
            "claimant": claimant,
            "custodian": claimant,
            "status": "已签出",
            "equipment_entry_id": None,
            "created_at": _business_now(),
            "idempotency_key": key or "",
        }
        store.rows(CLAIMS).append(claim)
        _finish_request(request_row, claim_no)

        tool["claimed_qty"] = int(tool.get("claimed_qty") or 0) + qty
        tool["custodian"] = claimant
        if int(tool.get("required_qty") or 0) <= int(tool["claimed_qty"]) + int(tool.get("shortage_qty") or 0):
            tool["status"] = "已签出"
        elif tool["claimed_qty"] > 0:
            tool["status"] = "部分签出"
        if segment["id"] not in doc.get("segment_ids", []):
            doc["segment_ids"] = [*doc.get("segment_ids", []), segment["id"]]
        entry = _sync_equipment("领用", tool, claimant, segment)
        claim["equipment_entry_id"] = entry["id"]
        _append_fireline_claim(segment, claim, tool)
        segment["status"] = _segment_status(segment, store.rows(TOOLS))
        return {"ok": True, "replay": False, "claim": claim, "tool": _decorate_tool(tool)}


def report_shortage(export_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    """缺件回执：让隔离带开设人员知道哪一段仍缺工具。"""
    segment_ref = payload.get("for_segment") or payload.get("segment_name")
    tool_ref = payload.get("tool") or payload.get("tool_id") or payload.get("tool_name")
    if not segment_ref or not tool_ref:
        raise DeliveryError("target_required", "必须指定缺件区段和工具")
    key = payload.get("idempotency_key")
    payload_fp = {"scope": "shortage", "export_no": export_no, "segment": segment_ref,
                  "tool": tool_ref, "reported_by": payload.get("reported_by"),
                  "shortage_qty": _as_qty(payload.get("shortage_qty"))}
    with store.edit_many(TASKS, SEGMENTS, TOOLS, DOCS, CLAIMS, SHORTAGES,
                         REQUESTS, EQUIPMENT, FIRELINE):
        doc = _doc(export_no)
        task = _task(doc["task_id"])
        request_row = _begin_request("shortage", payload_fp, key)
        replay_no = _replay(request_row)
        if replay_no:
            return {"ok": True, "replay": True, "shortage": _find(store.rows(SHORTAGES), receipt_no=replay_no)}

        segment = _resolve_segment(task, segment_ref)
        tool = _resolve_tool(task, segment, tool_ref)
        shortage_qty = _as_qty(payload.get("shortage_qty"))
        if shortage_qty <= 0:
            raise DeliveryError("qty_invalid", "缺件数量必须大于 0")
        already_short = sum(
            int(s.get("shortage_qty") or 0)
            for s in store.rows(SHORTAGES)
            if s.get("tool_id") == tool["id"] and s.get("status") == "待补件"
        )
        if already_short + shortage_qty > int(tool.get("required_qty") or 0):
            raise DeliveryError("shortage_exceeds", "缺件累计超过该工具的需求份额")
        receipt_no = f"SHT-{task['task_no'].split('-')[-1]}-{len(store.rows(SHORTAGES)) + 1:02d}"
        shortage = {
            "id": _next_id(store.rows(SHORTAGES)),
            "receipt_no": receipt_no,
            "export_no": export_no,
            "batch_no": task["batch_no"],
            "segment_id": segment["id"],
            "segment_name": segment["segment_name"],
            "handling_no": segment["handling_no"],
            "tool_id": tool["id"],
            "tool_name": tool["tool_name"],
            "shortage_qty": shortage_qty,
            "reason": payload.get("reason") or "",
            "reported_by": payload.get("reported_by") or segment.get("custodian"),
            "status": "待补件",
            "fireline_entry_id": segment.get("build_entry_id"),
            "created_at": _business_now(),
            "idempotency_key": key or "",
        }
        store.rows(SHORTAGES).append(shortage)
        _finish_request(request_row, receipt_no)

        tool["shortage_qty"] = int(tool.get("shortage_qty") or 0) + shortage_qty
        if tool.get("status") not in LOCKED_TOOL_STATUS:
            tool["status"] = "缺件待补"
        _append_fireline_note(segment, shortage, tool)
        if segment["id"] not in doc.get("segment_ids", []):
            doc["segment_ids"] = [*doc.get("segment_ids", []), segment["id"]]
        segment["status"] = _segment_status(segment, store.rows(TOOLS))
        return {"ok": True, "replay": False, "shortage": shortage, "tool": _decorate_tool(tool)}


def restock_tool(export_no: str, payload: dict[str, Any]) -> dict[str, Any]:
    """补件到货：冲减缺件回执并恢复可领用，已签出的份额不动。"""
    segment_ref = payload.get("for_segment") or payload.get("segment_name")
    tool_ref = payload.get("tool") or payload.get("tool_name")
    key = payload.get("idempotency_key")
    qty = _as_qty(payload.get("qty"))
    with store.edit_many(TASKS, SEGMENTS, TOOLS, DOCS, CLAIMS, SHORTAGES, REQUESTS, FIRELINE):
        doc = _doc(export_no)
        task = _task(doc["task_id"])
        segment = _resolve_segment(task, segment_ref)
        tool = _resolve_tool(task, segment, tool_ref)
        request_row = _begin_request(
            "restock",
            {"scope": "restock", "export_no": export_no, "segment": segment["id"],
             "tool": tool["id"], "qty": qty},
            key,
        )
        if _replay(request_row):
            return {"ok": True, "replay": True, "tool": _decorate_tool(tool)}
        if qty <= 0:
            raise DeliveryError("qty_invalid", "补件数量必须大于 0")
        open_short = sum(
            int(s.get("shortage_qty") or 0)
            for s in store.rows(SHORTAGES)
            if s.get("tool_id") == tool["id"] and s.get("status") == "待补件"
        )
        if qty > open_short:
            raise DeliveryError("restock_exceeds", f"该工具只有 {open_short} 件缺件未补齐")
        _sync_shortage_resolution(tool, qty)
        tool["shortage_qty"] = sum(
            int(row.get("shortage_qty") or 0)
            for row in store.rows(SHORTAGES)
            if row.get("tool_id") == tool["id"] and row.get("status") == "待补件"
        )
        if tool.get("shortage_qty") == 0 and tool.get("claimed_qty") == 0:
            tool["status"] = "待领用"
        elif tool.get("shortage_qty") == 0 and tool.get("claimed_qty") and int(tool["claimed_qty"]) >= int(tool.get("required_qty") or 0):
            tool["status"] = "已签出"
        elif tool.get("shortage_qty") == 0:
            tool["status"] = "部分签出"
        segment["status"] = _segment_status(segment, store.rows(TOOLS))
        _mark_restocked(segment, tool, qty)
        _finish_request(request_row, export_no)
        return {"ok": True, "replay": False, "tool": _decorate_tool(tool)}


# --------------------------------------------------------------- 辅助写回


def _resolve_segment(task: dict[str, Any], ref: Any) -> dict[str, Any]:
    segments = _segments_of(task)
    if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
        segment = _find(segments, id=int(ref))
    else:
        segment = next((s for s in segments if s.get("segment_name") == str(ref)), None)
    if segment is None:
        raise DeliveryError("segment_not_in_task", f"区段「{ref}」不属于保障任务 {task['task_no']}")
    return segment


def _resolve_tool(task: dict[str, Any], segment: dict[str, Any], ref: Any) -> dict[str, Any]:
    tools = _tools_of(task)
    tool = None
    if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
        tool = _find(tools, id=int(ref))
    else:
        tool = _find(tools, tool_name=str(ref), segment_id=segment["id"])
        if tool is None:
            tool = next(
                (t for t in tools
                 if t.get("tool_name") == str(ref) and t.get("shared")
                 and t.get("shared_with_segment_id") == segment["id"]),
                None,
            )
    if tool is None:
        raise DeliveryError("tool_not_found", f"该区段清单里没有工具「{ref}」")
    if tool.get("segment_id") != segment["id"]:
        if tool.get("shared") and tool.get("shared_with_segment_id") == segment["id"]:
            return tool
        raise DeliveryError("tool_not_in_segment", f"工具「{tool['tool_name']}」不在本区段清单内")
    return tool


def _sync_equipment(action: str, tool: dict[str, Any], claimant: str, segment: dict[str, Any]) -> dict[str, Any]:
    """装备使用模块按份额登记领用，与区段导出的待补工具清单联动。"""
    rows = store.rows(EQUIPMENT)
    entry = _find(rows, 装备名称=tool["tool_name"])
    if entry is None:
        entry = {
            "id": _next_id(rows),
            "status": "待机",
            "pending": True,
            "abnormal": False,
            "装备名称": tool["tool_name"],
            "装备类型": tool.get("equipment_type") or tool["tool_name"],
            "存放地点": tool.get("custodian") or "物资库",
            "使用状态": "待机",
            "保养日期": "",
            "责任人": claimant,
            "登记日期": _business_now()[:10],
            "备注说明": f"由导出凭条 {tool.get('export_no')} 的待补工具清单新增",
            "_cross_refs": {},
        }
        rows.append(entry)
    entry["status"] = "使用中" if action == "领用" else entry.get("status", "待机")
    entry["使用状态"] = "使用中" if action == "领用" else entry.get("使用状态", "待机")
    entry["责任人"] = claimant
    entry["pending"] = False
    cross = entry.setdefault("_cross_refs", {})
    refs = cross.setdefault("delivery_tools", [])
    if tool["id"] not in refs:
        refs.append(tool["id"])
    return entry


def _shortage_note(shortage: dict[str, Any], tool_name: str, when: str | None = None) -> str:
    return (
        f"{when or _business_now()} 缺件回执 {shortage['receipt_no']}：{shortage['segment_name']}"
        f"（{shortage['handling_no']}）缺 {tool_name} {shortage['shortage_qty']} 件，待补"
    )


def _fireline_entry(segment: dict[str, Any]):
    entry = store.find(FIRELINE, segment.get("build_entry_id"))
    if entry is None:
        entry = _find(store.rows(FIRELINE), 开设位置=f"{segment['task_no']} {segment['segment_name']}")
    return entry


def _link_fireline(entry, kind: str, row_id: int) -> None:
    cross = entry.setdefault("_cross_refs", {})
    refs = cross.setdefault(kind, [])
    if row_id not in refs:
        refs.append(row_id)


def _append_fireline_note(segment: dict[str, Any], shortage: dict[str, Any], tool: dict[str, Any]) -> None:
    """缺件回执回写到隔离带开设记录，现场指挥能查到哪一段还缺工具。"""
    entry = _fireline_entry(segment)
    if entry is None:
        return
    note = _shortage_note(shortage, tool["tool_name"], shortage.get("created_at"))
    existing = str(entry.get("备注说明") or "").strip()
    if shortage["receipt_no"] not in existing:
        entry["备注说明"] = f"{existing}；{note}" if existing else note
    entry["abnormal"] = True
    entry["pending"] = True
    _link_fireline(entry, "delivery_shortages", shortage["id"])


def _append_fireline_claim(segment: dict[str, Any], claim: dict[str, Any], tool: dict[str, Any]) -> None:
    entry = _fireline_entry(segment)
    if entry is None:
        return
    _link_fireline(entry, "delivery_claims", claim["id"])


def _link_export_to_fireline(segment: dict[str, Any], doc_no: str) -> None:
    """区段导出后让隔离带开设记录按区段找得到凭条。"""
    entry = _fireline_entry(segment)
    if entry is None:
        return
    cross = entry.setdefault("_cross_refs", {})
    refs = cross.setdefault("delivery_exports", [])
    if doc_no not in refs:
        refs.append(doc_no)


def _mark_restocked(segment: dict[str, Any], tool: dict[str, Any], qty: int) -> None:
    """补件到货后记一笔到隔离带开设记录，现场能看到缺件已闭环。"""
    entry = _fireline_entry(segment)
    if entry is None:
        return
    note = f"{_business_now()} 补件到货：{segment['segment_name']}（{segment['handling_no']}）补 {tool['tool_name']} {qty} 件"
    existing = str(entry.get("备注说明") or "").strip()
    if note not in existing:
        entry["备注说明"] = f"{existing}；{note}" if existing else note


def _sync_shortage_resolution(tool: dict[str, Any], qty: int) -> None:
    remaining = qty
    for row in store.rows(SHORTAGES):
        if remaining <= 0:
            break
        if row.get("tool_id") == tool["id"] and row.get("status") == "待补件":
            consume = min(remaining, int(row.get("shortage_qty") or 0))
            row["shortage_qty"] = int(row["shortage_qty"]) - consume
            remaining -= consume
            if row["shortage_qty"] <= 0:
                row["status"] = "已补齐"
                row["resolved_at"] = _business_now()
    if remaining:
        raise DeliveryError("restock_exceeds", "补件数量超过未补齐的缺件回执")


# --------------------------------------------------------------- 签收 / 查询


def sign_receipt(payload: dict[str, Any]) -> dict[str, Any]:
    """保障队签收后封存快照，旧清单仍可按导出号查到当时的长度和工具。"""
    doc_no = payload.get("export_no") or payload.get("doc_no")
    signed_by = str(payload.get("signed_by") or "").strip()
    if not doc_no or not signed_by:
        raise DeliveryError("sign_payload", "签收必须填写导出号和签收人")
    key = payload.get("idempotency_key")
    with store.edit_many(TASKS, SEGMENTS, TOOLS, DOCS, SIGNATURES, REQUESTS):
        doc = _doc(doc_no)
        task = _task(doc["task_id"])
        request_row = _begin_request(
            "sign", {"scope": "sign", "export_no": doc_no, "signed_by": signed_by}, key
        )
        if _replay(request_row):
            return {"ok": True, "replay": True,
                    "signature": _find(store.rows(SIGNATURES), export_no=doc_no)}
        existing = _find(store.rows(SIGNATURES), export_no=doc_no)
        if existing:
            raise DeliveryError("already_signed", f"导出号 {doc_no} 已签收，不能重复签收")
        segments = [s for s in _segments_of(task) if s["id"] in doc.get("segment_ids", [])]
        tools = [t for t in _tools_of(task) if t["id"] in doc.get("tool_ids", [])]
        snapshot = receipt_snapshot(
            {
                "export_no": doc_no,
                "batch_no": doc["batch_no"],
                "fire_point": doc["fire_point"],
                "applicant": doc.get("applicant") or task.get("applicant"),
                "approved_at": task.get("approved_at"),
            },
            segments,
            tools,
        )
        signature = {
            "id": _next_id(store.rows(SIGNATURES)),
            "export_no": doc_no,
            "batch_no": doc["batch_no"],
            "signed_by": signed_by,
            "signed_at": _business_now(),
            "segment_ids": [s["id"] for s in segments],
            "tool_ids": [t["id"] for t in tools],
            "snapshot": snapshot,
            "digest": receipt_digest(
                json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
            ),
            "idempotency_key": key or "",
        }
        store.rows(SIGNATURES).append(signature)
        _finish_request(request_row, doc_no)
        return {"ok": True, "replay": False, "signature": signature}


def signed_document(export_no: str) -> dict[str, Any]:
    signature = _find(store.rows(SIGNATURES), export_no=export_no)
    if signature is None:
        raise DeliveryError("not_signed", f"导出号 {export_no} 尚未签收")
    return {"ok": True, "export_no": export_no, **signature}


def segment_status(export_no: str, segment_ref: Any, claimant: str | None = None) -> dict[str, Any]:
    """保障员查某段领用能推进到哪一步、共用工具由谁保管。"""
    doc = _doc(export_no)
    task = _task(doc["task_id"])
    segment = _resolve_segment(task, segment_ref)
    tools = _tools_of(task)
    segment_tools = _tools_for_segment(tools, segment["id"])
    viewer = claimant or str(segment.get("custodian") or "")
    shared_holders = []
    for tool in [t for t in segment_tools if t.get("shared")]:
        reason = _claim_block_reason(viewer, tool)
        shared_holders.append({
            "tool_id": tool["id"],
            "tool_name": tool["tool_name"],
            "owned_by_segment": tool.get("segment_name"),
            "shared_with": tool.get("shared_with"),
            "custodian": _holder_of(tool),
            "status": tool.get("status"),
            "claimable_now": not reason,
            "blocked_reason": reason,
        })
    handling_claim = _find(store.rows(CLAIMS), handling_no=segment["handling_no"])
    handling = _handling_of(segment)
    shortages = [s for s in store.rows(SHORTAGES) if s.get("segment_id") == segment["id"]]
    open_shortages = [s for s in shortages if s.get("status") == "待补件"]
    status = _segment_status(segment, tools)
    if status == "已领完":
        step = "清单已全部签出，转入使用登记"
    elif status == "缺件待补":
        step = "可先领未缺件工具，缺件等补件回执闭环"
    elif status == "部分领用":
        step = "剩余份额可继续凭办理号登记"
    else:
        step = "可凭办理号发起领用；共用工具先确认保管人"
    if any(h["blocked_reason"] for h in shared_holders):
        step += "；共用工具当前由他人保管，需协调"
    return {
        "ok": True,
        "export_no": export_no,
        "batch_no": task["batch_no"],
        "task_no": task["task_no"],
        "handling_no": segment["handling_no"],
        "viewer": viewer,
        "segment": _decorate_segment(segment, tools),
        "handling_claim": handling_claim,
        "handling": handling,
        "claims": [c for c in store.rows(CLAIMS) if c.get("segment_id") == segment["id"]],
        "open_shortages": open_shortages,
        "shortages": shortages,
        "tools": [_decorate_tool(t) for t in segment_tools],
        "shared_holders": shared_holders,
        "responsible": (handling or {}).get("issued_to", segment.get("custodian")),
        "progress": {
            "status": status,
            "next_step": step,
            "claimable_tools": [
                t["tool_name"] for t in segment_tools
                if _available_qty(t) > 0 and not _claim_block_reason(viewer, t)
            ],
            "locked_tools": [t["tool_name"] for t in segment_tools if t.get("claimed_qty")],
            "pending_restock": sum(int(s.get("shortage_qty") or 0) for s in open_shortages),
        },
    }


def tool_holders(export_no: str, tool_ref: Any, claimant: str | None = None) -> dict[str, Any]:
    """同一件工具交给谁保管：谁已签出、谁还能新增实际领用、谁要等待协调。"""
    doc = _doc(export_no)
    task = _task(doc["task_id"])
    tools = _tools_of(task)
    if isinstance(tool_ref, int) or (isinstance(tool_ref, str) and tool_ref.isdigit()):
        tool = _find(tools, id=int(tool_ref))
    else:
        tool = next((t for t in tools if t.get("tool_name") == str(tool_ref)), None)
    if tool is None:
        raise DeliveryError("tool_not_found", f"导出凭条 {export_no} 下没有工具「{tool_ref}」")
    claims = [c for c in store.rows(CLAIMS) if c.get("tool_id") == tool["id"]]
    signed = [c for c in claims if c.get("status") == "已签出"]
    segment = _resolve_segment(task, tool["segment_id"])
    reason = _claim_block_reason(claimant or "", tool)
    return {
        "ok": True,
        "export_no": export_no,
        "tool_id": tool["id"],
        "tool_name": tool["tool_name"],
        "owned_by_segment": tool.get("segment_name"),
        "shared": bool(tool.get("shared")),
        "shared_with": tool.get("shared_with"),
        "required_qty": tool.get("required_qty"),
        "claimed_qty": tool.get("claimed_qty"),
        "shortage_qty": tool.get("shortage_qty"),
        "holder": _holder_of(tool, claims),
        "handling_no": segment.get("handling_no"),
        "signed_claims": signed,
        "all_claims": claims,
        "coordination_note": reason or "可直接领取，签出后由领用人保管",
        "can_add_actual_claim": not reason,
        "next_hint": "可直接新增实际领用" if not reason else "需先与保管人协调，暂不能重复领用",
    }


def task_detail(task_id: int) -> dict[str, Any]:
    """一个保障任务的区段、工具与凭条；供页面按任务查看。"""
    task = _task(task_id)
    segments = _segments_of(task)
    tools = _tools_of(task)
    docs = [d for d in store.rows(DOCS) if d.get("task_id") == task_id]
    return {
        "ok": True,
        "task": task,
        "segments": [_decorate_segment(s, tools) for s in segments],
        "tools": [_decorate_tool(t) for t in tools],
        "documents": [
            {
                "doc_no": d["doc_no"],
                "kind": d["kind"],
                "parent_export_no": d.get("parent_export_no"),
                "segment_ids": d.get("segment_ids", []),
                "created_at": d.get("created_at"),
                "digest": d.get("digest"),
                "receipt_url": f"/api/delivery/documents/{d['doc_no']}/receipt",
            }
            for d in docs
        ],
        "fireline": [row for row in fireline_view() if row.get("task_no") == task["task_no"]],
    }


def summary() -> dict[str, Any]:
    tasks = store.rows(TASKS)
    docs = store.rows(DOCS)
    signatures = store.rows(SIGNATURES)
    shortages = [s for s in store.rows(SHORTAGES) if s.get("status") == "待补件"]
    tools = store.rows(TOOLS)
    rounds = []
    for task in tasks:
        task_tools = [t for t in tools if t.get("task_id") == task["id"]]
        signed = next((s for s in signatures if s.get("export_no") == task.get("export_no")), None)
        rounds.append({
            "task_no": task["task_no"],
            "fire_point": task["fire_point"],
            "status": task.get("status"),
            "export_no": task.get("export_no", ""),
            "batch_no": task.get("batch_no"),
            "doc_nos": [d["doc_no"] for d in docs if d.get("task_id") == task["id"]],
            "segments": [s["segment_name"] for s in _segments_of(task)],
            "signed_by": signed.get("signed_by") if signed else "",
            "signed_at": signed.get("signed_at") if signed else "",
            "tool_summary": {
                "total": len(task_tools),
                "signed": sum(1 for t in task_tools if t.get("status") in LOCKED_TOOL_STATUS),
                "pending": sum(1 for t in task_tools if t.get("status") == "待领用"),
                "shortage": sum(int(t.get("shortage_qty") or 0) for t in task_tools),
            },
        })
    return {
        "ok": True,
        "tasks": tasks,
        "exports": [d for d in docs if d.get("kind") == "export"],
        "supplements": [d for d in docs if d.get("kind") == "supplement"],
        "signatures": signatures,
        "open_shortages": shortages,
        "rounds": rounds,
        "stats": {
            "task_count": len(tasks),
            "export_count": sum(1 for d in docs if d.get("kind") == "export"),
            "supplement_count": sum(1 for d in docs if d.get("kind") == "supplement"),
            "signed_count": len(signatures),
            "shortage_segments": sorted({s.get("segment_name") for s in shortages}),
            "locked_tools": sum(1 for t in tools if t.get("status") in LOCKED_TOOL_STATUS),
            "pending_tools": sum(1 for t in tools if t.get("status") == "待领用"),
        },
    }


def _shortage_totals(shortages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, dict[str, Any]] = {}
    for row in shortages:
        if row.get("status") != "待补件":
            continue
        item = totals.setdefault(
            row["tool_name"], {"tool_name": row["tool_name"], "shortage_qty": 0, "receipt_nos": []}
        )
        item["shortage_qty"] += int(row.get("shortage_qty") or 0)
        item["receipt_nos"].append(row["receipt_no"])
    return list(totals.values())


def fireline_view() -> list[dict[str, Any]]:
    """隔离带开设人员视角：每段仍缺哪些工具、办理号挂谁名下。"""
    rows = []
    all_tools = store.rows(TOOLS)
    for segment in store.rows(SEGMENTS):
        tools = _tools_for_segment(all_tools, segment["id"])
        shortages = [s for s in store.rows(SHORTAGES) if s.get("segment_id") == segment["id"]]
        rows.append({
            "task_no": segment.get("task_no"),
            "fire_point": segment.get("fire_point"),
            "segment_name": segment["segment_name"],
            "handling_no": segment["handling_no"],
            "measured_length": segment.get("measured_length"),
            "export_no": segment.get("export_no", ""),
            "status": _segment_status(segment, all_tools),
            "tools": [_decorate_tool(t) for t in tools],
            "claims": [c for c in store.rows(CLAIMS) if c.get("segment_id") == segment["id"]],
            "shortages": shortages,
            "open_shortages": [s for s in shortages if s.get("status") == "待补件"],
            "shortage_totals": _shortage_totals(shortages),
            "note": segment.get("note", ""),
            "fireline_entry_id": segment.get("build_entry_id"),
        })
    return rows
