"""分段交付示例数据：一条已交付的保障任务（A段已签领、B段补报并加入共用工具），
以及另一火点同名为 A段的待交付任务，用来演示跨火点不混单。"""
from __future__ import annotations

from app.delivery_format import receipt_csv, receipt_digest, receipt_snapshot

TASK_ONE = "GT-2026-0007"
TASK_TWO = "GT-2026-0008"
EXPORT_ONE = "EXP-2026-0007"
BATCH_ONE = "BATCH-2026-0007"

SEGMENTS = [
    {
        "id": 1,
        "task_id": 1,
        "task_no": TASK_ONE,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "fire_point": "FR-002（北山林区树冠火）",
        "fire_point_key": "fr-002（北山林区树冠火）",
        "segment_name": "A段",
        "measured_length": 800,
        "handling_no": "A-2026-0007-01",
        "custodian": "周林",
        "build_entry_id": 2,
        "approved": True,
        "source": "首次导出",
        "status": "已领完",
        "note": "保障队已领A段并签出两件工具",
    },
    {
        "id": 2,
        "task_id": 1,
        "task_no": TASK_ONE,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "fire_point": "FR-002（北山林区树冠火）",
        "fire_point_key": "fr-002（北山林区树冠火）",
        "segment_name": "B段",
        "measured_length": 760,
        "handling_no": "B-2026-0007-02",
        "custodian": "陆岩",
        "build_entry_id": 2,
        "approved": True,
        "source": "补报",
        "status": "缺件待补",
        "note": "导出断开后补报实测长度，并新增一项与A段共用的工具",
    },
    {
        "id": 3,
        "task_id": 2,
        "task_no": TASK_TWO,
        "export_no": "",
        "batch_no": "",
        "fire_point": "FR-001（松岭东坡火情）",
        "fire_point_key": "fr-001（松岭东坡火情）",
        "segment_name": "A段",
        "measured_length": 640,
        "handling_no": "A-2026-0008-01",
        "custodian": "陈立",
        "build_entry_id": 1,
        "approved": True,
        "source": "批准交付",
        "status": "待导出",
        "note": "与 FR-002 的 A段同名，但属于另一个火点的保障任务",
    },
]

TOOLS = [
    {
        "id": 1,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "task_id": 1,
        "segment_id": 1,
        "segment_name": "A段",
        "tool_name": "风力灭火机-X01",
        "equipment_type": "风力灭火机",
        "required_qty": 1,
        "claimed_qty": 1,
        "shortage_qty": 0,
        "shared": False,
        "shared_with": "",
        "shared_with_segment_id": None,
        "custodian": "周林",
        "status": "已签出",
        "note": "A段已签领，不可重新分配",
    },
    {
        "id": 2,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "task_id": 1,
        "segment_id": 1,
        "segment_name": "A段",
        "tool_name": "油锯-C03",
        "equipment_type": "油锯",
        "required_qty": 1,
        "claimed_qty": 1,
        "shortage_qty": 0,
        "shared": False,
        "shared_with": "",
        "shared_with_segment_id": None,
        "custodian": "周林",
        "status": "已签出",
        "note": "A段已签领，不可重新分配",
    },
    {
        "id": 3,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "task_id": 1,
        "segment_id": 2,
        "segment_name": "B段",
        "tool_name": "灭火拖把",
        "equipment_type": "灭火拖把",
        "required_qty": 4,
        "claimed_qty": 0,
        "shortage_qty": 1,
        "shared": False,
        "shared_with": "",
        "shared_with_segment_id": None,
        "custodian": "北山消防站（物资库）",
        "status": "缺件待补",
        "note": "库存缺一把，已回执补件",
    },
    {
        "id": 4,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "task_id": 1,
        "segment_id": 2,
        "segment_name": "B段",
        "tool_name": "背负式水枪",
        "equipment_type": "背负式水枪",
        "required_qty": 2,
        "claimed_qty": 0,
        "shortage_qty": 0,
        "shared": False,
        "shared_with": "",
        "shared_with_segment_id": None,
        "custodian": "北山消防站（物资库）",
        "status": "待领用",
        "note": "B段保障员可凭办理号领用",
    },
    {
        "id": 5,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "task_id": 1,
        "segment_id": 2,
        "segment_name": "B段",
        "tool_name": "高压细水雾枪-S01",
        "equipment_type": "高压细水雾枪",
        "required_qty": 1,
        "claimed_qty": 0,
        "shortage_qty": 0,
        "shared": True,
        "shared_with": "A段",
        "shared_with_segment_id": 1,
        "custodian": "北山消防站（物资库）",
        "status": "待领用",
        "note": "与A段共用，一件实物只发一次，先领者保管",
    },
    {
        "id": 6,
        "export_no": "",
        "batch_no": "",
        "task_id": 2,
        "segment_id": 3,
        "segment_name": "A段",
        "tool_name": "灭火拖把",
        "equipment_type": "灭火拖把",
        "required_qty": 6,
        "claimed_qty": 0,
        "shortage_qty": 0,
        "shared": False,
        "shared_with": "",
        "shared_with_segment_id": None,
        "custodian": "松岭物资仓库",
        "status": "待领用",
        "note": "待导出后生成可领装备",
    },
]

TASK_ROWS = [
    {
        "id": 1,
        "task_no": TASK_ONE,
        "fire_point": "FR-002（北山林区树冠火）",
        "fire_point_key": "fr-002（北山林区树冠火）",
        "status": "补报中",
        "approved_by": "刘巡山",
        "approved_at": "2026-09-03 09:20",
        "applicant": "北山巡护队",
        "batch_no": BATCH_ONE,
        "export_no": EXPORT_ONE,
        "segment_ids": [1, 2],
        "note": "本次批准交付A段、B段",
    },
    {
        "id": 2,
        "task_no": TASK_TWO,
        "fire_point": "FR-001（松岭东坡火情）",
        "fire_point_key": "fr-001（松岭东坡火情）",
        "status": "已批准",
        "approved_by": "孙救火",
        "approved_at": "2026-09-03 08:50",
        "applicant": "松岭巡护队",
        "batch_no": "",
        "export_no": "",
        "segment_ids": [3],
        "note": "待交付；即使与 FR-002 区段同名，也不得并入同一份文件",
    },
]

EXPORT_DOC = {
    "id": 1,
    "doc_no": EXPORT_ONE,
    "kind": "export",
    "parent_export_no": "",
    "task_id": 1,
    "task_no": TASK_ONE,
    "batch_no": BATCH_ONE,
    "fire_point": "FR-002（北山林区树冠火）",
    "fire_point_key": "fr-002（北山林区树冠火）",
    "applicant": "北山巡护队",
    "segment_ids": [1, 2],
    "tool_ids": [1, 2, 3, 4, 5],
    "created_at": "2026-09-03 09:30",
    "idempotency_key": "seed-export-0007",
}

SUPPLEMENT_DOC = {
    "id": 2,
    "doc_no": "SUP-2026-0007-01",
    "kind": "supplement",
    "parent_export_no": EXPORT_ONE,
    "task_id": 1,
    "task_no": TASK_ONE,
    "batch_no": BATCH_ONE,
    "fire_point": "FR-002（北山林区树冠火）",
    "fire_point_key": "fr-002（北山林区树冠火）",
    "applicant": "陆岩",
    "segment_ids": [2],
    "tool_ids": [5],
    "created_at": "2026-09-03 11:10",
    "idempotency_key": "seed-supplement-0007-01",
}

HANDLINGS = [
    {
        "id": 1,
        "handling_no": "A-2026-0007-01",
        "task_id": 1,
        "task_no": TASK_ONE,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "segment_id": 1,
        "segment_name": "A段",
        "issued_to": "周林",
        "issued_at": "2026-09-03 09:35",
        "status": "在办",
        "responsibility": "A段已签出两件工具，剩余共用工具份额仍由周林保管",
    },
    {
        "id": 2,
        "handling_no": "B-2026-0007-02",
        "task_id": 1,
        "task_no": TASK_ONE,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "segment_id": 2,
        "segment_name": "B段",
        "issued_to": "陆岩",
        "issued_at": "2026-09-03 10:40",
        "status": "在办",
        "responsibility": "B段只领了办理号，补报与缺件责任仍挂在陆岩名下",
    },
]

CLAIMS = [
    {
        "id": 1,
        "claim_no": "CLM-2026-0007-01",
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "segment_id": 1,
        "segment_name": "A段",
        "handling_no": "A-2026-0007-01",
        "tool_id": 1,
        "tool_name": "风力灭火机-X01",
        "qty": 1,
        "claimant": "周林",
        "custodian": "周林",
        "status": "已签出",
        "equipment_entry_id": 1,
        "created_at": "2026-09-03 10:05",
        "idempotency_key": "seed-claim-0007-01",
    },
    {
        "id": 2,
        "claim_no": "CLM-2026-0007-02",
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "segment_id": 1,
        "segment_name": "A段",
        "handling_no": "A-2026-0007-01",
        "tool_id": 2,
        "tool_name": "油锯-C03",
        "qty": 1,
        "claimant": "周林",
        "custodian": "周林",
        "status": "已签出",
        "equipment_entry_id": 2,
        "created_at": "2026-09-03 10:08",
        "idempotency_key": "seed-claim-0007-02",
    },
]

SHORTAGES = [
    {
        "id": 1,
        "receipt_no": "SHT-2026-0007-01",
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "segment_id": 2,
        "segment_name": "B段",
        "handling_no": "B-2026-0007-02",
        "tool_id": 3,
        "tool_name": "灭火拖把",
        "shortage_qty": 1,
        "reason": "仓库现有一把待保养，先回执缺件",
        "reported_by": "陆岩",
        "status": "待补件",
        "fireline_entry_id": 2,
        "created_at": "2026-09-03 11:20",
        "idempotency_key": "seed-shortage-0007-01",
    },
]

REQUESTS = [
    {"id": 1, "scope": "export", "ref": "1", "key": "seed-export-0007", "created_at": "2026-09-03 09:30"},
    {"id": 2, "scope": "supplement", "ref": "SUP-2026-0007-01", "key": "seed-supplement-0007-01", "created_at": "2026-09-03 11:10"},
    {"id": 3, "scope": "claim", "ref": "CLM-2026-0007-01", "key": "seed-claim-0007-01", "created_at": "2026-09-03 10:05"},
    {"id": 4, "scope": "claim", "ref": "CLM-2026-0007-02", "key": "seed-claim-0007-02", "created_at": "2026-09-03 10:08"},
    {"id": 5, "scope": "shortage", "ref": "SHT-2026-0007-01", "key": "seed-shortage-0007-01", "created_at": "2026-09-03 11:20"},
]


def _with_content(docs):
    for doc in docs:
        if doc["kind"] == "supplement":
            segment_ids, tool_ids = [2], [5]
        else:
            segment_ids, tool_ids = [1, 2], [tool["id"] for tool in TOOLS]
        segments = [s for s in SEGMENTS if s["id"] in segment_ids]
        tools = [t for t in TOOLS if t["id"] in tool_ids]
        batch = {"export_no": doc["doc_no"], "batch_no": doc["batch_no"]}
        content = receipt_csv(batch, segments, tools)
        doc["content"] = content
        doc["digest"] = receipt_digest(content)
        doc["batch_export_no"] = doc["doc_no"] if doc["kind"] == "export" else doc["parent_export_no"]
    return docs


def _signed_snapshot():
    from app.delivery_format import receipt_snapshot

    segments = [s for s in SEGMENTS if s["id"] in (1, 2)]
    tools = [t for t in TOOLS if t["id"] in (1, 2, 3, 4, 5)]
    batch = {"export_no": EXPORT_ONE, "batch_no": BATCH_ONE,
             "fire_point": "FR-002（北山林区树冠火）", "applicant": "北山巡护队",
             "approved_at": "2026-09-03 09:20"}
    return receipt_snapshot(batch, segments, tools)


SIGNATURES = [
    {
        "id": 1,
        "export_no": EXPORT_ONE,
        "batch_no": BATCH_ONE,
        "signed_by": "周林",
        "signed_at": "2026-09-03 12:00",
        "segment_ids": [1, 2],
        "tool_ids": [1, 2, 3, 4, 5],
        "snapshot": _signed_snapshot(),
        "digest": "",
    }
]

DELIVERY_SEED_ROWS = {
    "delivery_tasks": TASK_ROWS,
    "delivery_segments": SEGMENTS,
    "delivery_tools": TOOLS,
    "delivery_docs": _with_content([EXPORT_DOC, SUPPLEMENT_DOC]),
    "delivery_claims": CLAIMS,
    "delivery_shortages": SHORTAGES,
    "delivery_handlings": HANDLINGS,
    "delivery_signatures": SIGNATURES,
    "delivery_requests": REQUESTS,
}


def _stamp_signatures():
    import hashlib
    import json

    for row in DELIVERY_SEED_ROWS["delivery_signatures"]:
        row["digest"] = hashlib.sha256(
            json.dumps(row["snapshot"], ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()


_stamp_signatures()
