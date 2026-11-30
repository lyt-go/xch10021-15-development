"""柱芯分样清单领域服务：批量分样凭据、深段校验、污染停用与补采处置。

规则要点：
- 同一母芯、同一化验用途的分样深度区间不得重叠（端点相接允许，半开区间 [a, b)）；
- 分段端点不得越过母芯实取长度；
- 母芯污染标记迟到时，深段相交的分样自动呈现「停用补采」，其余深段照常可用；
- 已停用/已处置的分样不得再走正常流转，也不能作为污染源排查的正常证据。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.domain import (
    DomainError,
    active_contamination,
    depth_text,
    find_by_field,
    find_row,
    intervals_overlap,
    parse_number,
    parse_remark,
)
from app.store import store

MODULE = "core_aliquot"


class CoreAliquotService(BaseModuleService):
    MODULE = MODULE
    ENTITY = "柱芯分样"
    OPERATION_TERM = "登记分样"
    LIST_FIELDS = [
        "分样编号", "母芯编号", "起深度cm", "止深度cm", "化验用途",
        "样袋编号", "分样人", "分样日期", "处置去向", "备注说明",
    ]
    REQUIRED_FIELDS = ["分样编号", "母芯编号", "起深度cm", "止深度cm", "化验用途", "样袋编号"]
    STATUS_ORDER = ["待领用", "已领用", "停用待补采", "已处置"]
    ACTION_RULES = {"领用分样": "已领用", "停用补采": "停用待补采", "完成处置": "已处置"}
    NEGATIVE_ACTIONS = ["停用补采", "完成处置"]

    # ---- 登记：母芯边界 + 同用途深度区间不重叠 ----
    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        aliquot_no = str(values.get("分样编号") or "").strip()
        if find_by_field(MODULE, "分样编号", aliquot_no):
            raise DomainError(f"分样编号 {aliquot_no} 已存在，一袋实物样只能登记一次")
        bag_no = str(values.get("样袋编号") or "").strip()
        if find_by_field(MODULE, "样袋编号", bag_no):
            raise DomainError(f"样袋编号 {bag_no} 已对应实际样品，不得重复建袋")

        core_no = str(values.get("母芯编号") or "").strip()
        core = find_by_field("sediment_core", "柱芯编号", core_no)
        if core is None:
            raise DomainError(f"母芯 {core_no} 未登记，无法分样")
        core_length = parse_number(core.get("实取长度cm"), "母芯实取长度")

        start = parse_number(values.get("起深度cm"), "起深度cm")
        end = parse_number(values.get("止深度cm"), "止深度cm")
        if start < 0:
            raise DomainError("起深度cm不能小于0")
        if end <= start:
            raise DomainError("止深度cm必须大于起深度cm")
        if end > core_length or start > core_length:
            raise DomainError(
                f"分样端点 {depth_text(start)}-{depth_text(end)}cm 越过母芯 {core_no} "
                f"实取长度 {depth_text(core_length)}cm"
            )
        purpose = str(values.get("化验用途") or "").strip()
        for row in store.rows(MODULE):
            if str(row.get("母芯编号", "")).strip() != core_no:
                continue
            if str(row.get("化验用途", "")).strip() != purpose:
                continue
            existing = (parse_number(row.get("起深度cm"), "起深度cm"),
                        parse_number(row.get("止深度cm"), "止深度cm"))
            if intervals_overlap(existing, (start, end)):
                raise DomainError(
                    f"母芯 {core_no} 的「{purpose}」用途已存在分样 "
                    f"{row.get('分样编号')}（{depth_text(existing[0])}-{depth_text(existing[1])}cm），"
                    f"深度区间不得重叠"
                )

        normalized = dict(values)
        normalized["起深度cm"] = depth_text(start)
        normalized["止深度cm"] = depth_text(end)
        normalized["处置去向"] = str(values.get("处置去向") or "")
        return super()._create_entry(normalized)

    # ---- 读取：补算迟到污染标记与实际深段，排查员据此识别停用样袋 ----
    def _enrich(self, row: dict[str, Any]) -> dict[str, Any]:
        item = dict(row)
        start = parse_number(row.get("起深度cm"), "起深度cm")
        end = parse_number(row.get("止深度cm"), "止深度cm")
        item["实际深段"] = f"{depth_text(start)}-{depth_text(end)}cm"
        marker = active_contamination(str(row.get("样袋编号", "")).strip(), start, end)
        item["污染标记"] = "停用补采" if marker else "正常"
        item["污染标记单"] = marker["id"] if marker else ""
        if marker and row.get("status") == "待领用":
            item["status"] = "停用待补采"
        item["可作正常证据"] = not (
            marker or row.get("status") in ("停用待补采", "已处置")
        )
        return item

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        rows, total = super().list_entries(**kwargs)
        return [self._enrich(row) for row in rows], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        row = super().get_entry(entry_id)
        return self._enrich(row) if row else None

    # ---- 动作：停用/处置必须留去向，污染未解除前不得回到正常流转 ----
    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = find_row(MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        start = parse_number(entry.get("起深度cm"), "起深度cm")
        end = parse_number(entry.get("止深度cm"), "止深度cm")
        marker = active_contamination(str(entry.get("样袋编号", "")).strip(), start, end)

        if action == "领用分样":
            if entry["status"] in ("停用待补采", "已处置"):
                return None, f"分样 {entry.get('分样编号')} 已{entry['status']}，不得再领用"
            if marker:
                return None, (
                    f"母芯污染标记（标记单 {marker['id']}）覆盖分样 "
                    f"{entry.get('分样编号')} 深段，请停用并补采，不得领用"
                )
        if action == "完成处置":
            # 迟到污染标记的停用状态在读取时派生，这里以标记或已落库状态共同认定。
            if entry["status"] != "停用待补采" and marker is None:
                return None, "仅停用待补采的分样可以完成污染处置"
            detail = parse_remark(remark)
            destination = str(detail.get("处置去向") or remark or "").strip()
            if not destination:
                return None, "完成处置必须在备注中写明处置去向，保留实物去向凭据"
            entry["处置去向"] = destination
        if action == "停用补采":
            if entry["status"] == "已处置":
                return None, "已处置分样不能重复停用"
        entry["status"] = target
        entry["pending"] = target not in ("已处置",)
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
