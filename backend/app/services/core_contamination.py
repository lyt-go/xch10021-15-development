"""母芯污染标记领域服务：记录迟到污染标记并挂接受影响的重金属送检样袋。

污染标记按「样袋编号 + 污染深段」描述波及范围，分样清单读取时据此把
深段相交的分样呈现为停用待补采；处置完成后解除标记，分样可按补采流程恢复。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.domain import (
    DomainError,
    find_by_field,
    split_bags,
    split_pairs,
)


class CoreContaminationService(BaseModuleService):
    MODULE = "core_contamination"
    ENTITY = "母芯污染标记"
    OPERATION_TERM = "登记污染标记"
    LIST_FIELDS = [
        "标记编号", "母芯编号", "关联样袋编号", "污染深段", "污染物类型",
        "标记来源", "标记日期", "处置说明", "备注说明",
    ]
    REQUIRED_FIELDS = ["标记编号", "母芯编号", "关联样袋编号", "污染深段", "标记日期"]
    STATUS_ORDER = ["污染处置中", "已解除"]
    ACTION_RULES = {"解除标记": "已解除"}
    NEGATIVE_ACTIONS: list[str] = []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        marker_no = str(values.get("标记编号") or "").strip()
        if find_by_field(self.MODULE, "标记编号", marker_no):
            raise DomainError(f"污染标记编号 {marker_no} 已存在")
        core_no = str(values.get("母芯编号") or "").strip()
        if find_by_field("sediment_core", "柱芯编号", core_no) is None:
            raise DomainError(f"母芯 {core_no} 未登记，不能挂污染标记")
        bags = split_bags(values.get("关联样袋编号"))
        if not bags:
            raise DomainError("污染标记必须关联至少一个重金属送检样袋")
        for bag in bags:
            aliquot = find_by_field("core_aliquot", "样袋编号", bag)
            if aliquot is None:
                raise DomainError(f"样袋 {bag} 在柱芯分样清单中不存在，不能挂污染标记")
            if str(aliquot.get("母芯编号", "")).strip() != core_no:
                raise DomainError(f"样袋 {bag} 不属于母芯 {core_no}，标记与母芯不符")
        # 深段格式在登记阶段校验，避免后续分样匹配时静默失效。
        split_pairs(values.get("污染深段"), "污染深段")
        normalized = dict(values)
        normalized["关联样袋编号"] = "、".join(bags)
        normalized["处置说明"] = str(values.get("处置说明") or "")
        return super()._create_entry(normalized)

    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "解除标记" and not str(remark or "").strip():
            return None, "解除污染标记必须写明处置说明，保留处置凭据"
        return super()._run_action(entry_id, action, remark)
