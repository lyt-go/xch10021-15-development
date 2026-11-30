"""沉积物柱芯领域服务：母芯登记与迟到污染标记，分样端点以此处实取长度为界。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.domain import (
    DomainError,
    depth_text,
    find_by_field,
    parse_number,
)


class SedimentCoreService(BaseModuleService):
    MODULE = "sediment_core"
    ENTITY = "沉积物柱芯"
    OPERATION_TERM = "登记柱芯"
    LIST_FIELDS = [
        "柱芯编号", "采样站点", "采样日期", "实取长度cm", "岩性描述",
        "污染状态", "保管人", "备注说明",
    ]
    REQUIRED_FIELDS = ["柱芯编号", "采样站点", "实取长度cm"]
    STATUS_ORDER = ["在库", "停用"]
    ACTION_RULES = {"停用母芯": "停用"}
    NEGATIVE_ACTIONS = ["停用母芯"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        length = parse_number(values.get("实取长度cm"), "实取长度cm")
        if length <= 0:
            raise DomainError("实取长度cm必须大于0")
        core_no = str(values.get("柱芯编号") or "").strip()
        if find_by_field(self.MODULE, "柱芯编号", core_no):
            raise DomainError(f"柱芯编号 {core_no} 已登记，不得重复建档")
        normalized = dict(values)
        normalized["实取长度cm"] = depth_text(length)
        normalized["污染状态"] = str(values.get("污染状态") or "未标记")
        return super()._create_entry(normalized)
