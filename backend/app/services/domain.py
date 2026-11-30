"""柱芯分样领域共享工具：深度区间解析、签收单关联、污染标记判定与动作备注解析。"""
from __future__ import annotations

import json
import re
from typing import Any

from app.store import store


class DomainError(Exception):
    """领域校验失败：路由层把消息原样回传给前端，不改变既有响应结构。"""


def parse_number(value: Any, field: str) -> float:
    text = str(value if value is not None else "").strip()
    if not text:
        raise DomainError(f"缺少{field}，无法登记")
    try:
        number = float(text)
    except (TypeError, ValueError) as exc:
        raise DomainError(f"{field}必须是数字，实际收到：{text}") from exc
    return number


def depth_text(value: float) -> str:
    """深度落库为数字，展示时整数不带小数点。"""
    return str(int(value)) if float(value).is_integer() else str(value)


def parse_interval(value: Any, field: str = "深度区间") -> tuple[float, float]:
    """解析「0-20」「20~30」这类半开深度区间，约定左闭右开 [起点, 终点)。"""
    text = str(value if value is not None else "").strip()
    match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[-~～至到]\s*(-?\d+(?:\.\d+)?)\s*", text)
    if not match:
        raise DomainError(f"{field}格式应为「起-止」（如 0-20），实际收到：{text or '空'}")
    start, end = float(match.group(1)), float(match.group(2))
    if end <= start:
        raise DomainError(f"{field}终点必须大于起点，实际收到：{text}")
    return start, end


def split_bags(value: Any) -> list[str]:
    """签收单上的样袋编号支持顿号、逗号或分号分隔。"""
    if isinstance(value, (list, tuple)):
        parts = [str(item).strip() for item in value]
    else:
        parts = re.split(r"[、,;；\s]+", str(value or ""))
    return [part for part in parts if part]


def split_pairs(value: Any, field: str) -> list[tuple[float, float]]:
    pairs: list[tuple[float, float]] = []
    for piece in re.split(r"[、,;；\s]+", str(value or "")):
        if piece.strip():
            pairs.append(parse_interval(piece, field))
    return pairs


def intervals_overlap(left: tuple[float, float], right: tuple[float, float]) -> bool:
    """半开区间 [a, b)：仅端点相接（如 0-20 与 20-30）不算重叠。"""
    return left[0] < right[1] and right[0] < left[1]


def parse_remark(remark: str | None) -> dict[str, Any]:
    """动作备注支持 JSON 或「字段:值;字段:值」，用于携带处置去向等结构化信息。"""
    if not remark:
        return {}
    text = remark.strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = {}
        return data if isinstance(data, dict) else {}
    result: dict[str, Any] = {}
    for piece in text.split(";"):
        if "：" in piece:
            key, raw = piece.split("：", 1)
        elif ":" in piece:
            key, raw = piece.split(":", 1)
        else:
            continue
        result[key.strip()] = raw.strip()
    return result


def find_row(module: str, entry_id: int) -> dict[str, Any] | None:
    return next((row for row in store.rows(module) if row["id"] == entry_id), None)


def find_by_field(module: str, field: str, value: Any) -> dict[str, Any] | None:
    return next((row for row in store.rows(module) if str(row.get(field, "")) == str(value)), None)


def active_contamination(bag_no: str, start: float, end: float) -> dict[str, Any] | None:
    """返回与某分样实际深段相交、且尚未解除的母芯污染标记。"""
    for marker in store.rows("core_contamination"):
        if marker.get("status") != "污染处置中":
            continue
        if str(marker.get("关联样袋编号", "")).strip() != str(bag_no).strip():
            continue
        for marked in split_pairs(marker.get("污染深段"), "污染深段"):
            if intervals_overlap(marked, (start, end)):
                return marker
    return None


def bags_of_receipt(row: dict[str, Any]) -> list[str]:
    return split_bags(row.get("样袋编号"))
