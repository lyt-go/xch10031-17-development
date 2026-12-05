"""分段交付凭条排版：种子清单和运行时导出共用同一套列与格式。

凭条只列本次已批准交付的区段，因此重新下载时内容与首次导出完全一致；
长度为实测米数，工具数量按需求份额记录。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import Any

HEADER = [
    "导出号",
    "交付批次",
    "火点",
    "区段",
    "实测长度（米）",
    "工具名称",
    "装备类型",
    "需求数量",
    "已签领数量",
    "缺件数量",
    "保管人",
    "备注",
]


def _safe(value: Any) -> Any:
    """和通用导出一样，防止表格公式注入。"""
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return value


def receipt_csv(
    batch: dict[str, Any],
    segments: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> str:
    """按区段 + 工具逐行输出；没有工具的区段也保留一行实测长度。"""
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(HEADER)
    for segment in segments:
        segment_tools = [t for t in tools if t.get("segment_id") == segment.get("id")]
        if not segment_tools:
            segment_tools = [{}]
        for tool in segment_tools:
            note = ""
            if tool.get("shared"):
                note = f"与{tool.get('shared_with') or '另一区段'}共用"
                duplicate = next(
                    (t for t in tools
                     if t.get("shared") and t is not tool
                     and t.get("shared_with") == segment.get("segment_name")
                     and t.get("tool_name") == tool.get("tool_name")),
                    None,
                )
                if duplicate is not None:
                    note += "（另一段清单同列，实物一件）"
            row = [
                batch.get("export_no", ""),
                batch.get("batch_no", ""),
                segment.get("fire_point", ""),
                segment.get("segment_name", ""),
                segment.get("measured_length", 0),
                tool.get("tool_name", ""),
                tool.get("equipment_type", ""),
                tool.get("required_qty", ""),
                tool.get("claimed_qty", ""),
                tool.get("shortage_qty", ""),
                tool.get("custodian", segment.get("custodian", "")),
                note,
            ]
            writer.writerow([_safe(value) for value in row])
    return output.getvalue()


def receipt_digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def fingerprint(payload: Any) -> str:
    """幂等键绑定的请求指纹；同键不同指纹说明要写两份内容。"""
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def receipt_snapshot(
    batch: dict[str, Any],
    segments: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> dict[str, Any]:
    """签收后仍可按导出号查到的“当时长度和工具”。"""
    return {
        "export_no": batch.get("export_no"),
        "batch_no": batch.get("batch_no"),
        "fire_point": batch.get("fire_point"),
        "applicant": batch.get("applicant"),
        "approved_at": batch.get("approved_at"),
        "segments": [
            {
                "segment_id": segment.get("id"),
                "segment_name": segment.get("segment_name"),
                "measured_length": segment.get("measured_length"),
                "handling_no": segment.get("handling_no"),
                "custodian": segment.get("custodian"),
            }
            for segment in segments
        ],
        "tools": [
            {
                "segment_id": tool.get("segment_id"),
                "segment_name": tool.get("segment_name"),
                "task_no": tool.get("task_no"),
                "tool_name": tool.get("tool_name"),
                "equipment_type": tool.get("equipment_type"),
                "required_qty": tool.get("required_qty"),
                "claimed_qty": tool.get("claimed_qty"),
                "shortage_qty": tool.get("shortage_qty"),
                "shared": bool(tool.get("shared")),
                "shared_with": tool.get("shared_with"),
                "custodian": tool.get("custodian"),
            }
            for tool in tools
        ],
    }
