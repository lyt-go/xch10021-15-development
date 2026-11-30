"""实验室签收单领域服务：初送/复送凭据，复送不得加袋，退件须留去向。

签收单记录一袋或多袋实际样品送抵实验室的凭据：
- 同一实验室复送（再次签收）只能针对此前已签收过的同一批样袋，
  不允许借复送额外夹带一袋实际样品；
- 退件必须在动作备注写明退件去向（如「退件去向:样品库C柜」），去向缺失不予受理。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.domain import (
    DomainError,
    bags_of_receipt,
    find_by_field,
    find_row,
    parse_remark,
    split_bags,
)
from app.store import store

MODULE = "lab_receipt"


class LabReceiptService(BaseModuleService):
    MODULE = MODULE
    ENTITY = "实验室签收单"
    OPERATION_TERM = "登记签收单"
    LIST_FIELDS = [
        "签收单号", "实验室名称", "送样类型", "样袋编号", "签收人",
        "签收日期", "关联签收单", "退件去向", "备注说明",
    ]
    REQUIRED_FIELDS = ["签收单号", "实验室名称", "送样类型", "样袋编号", "签收日期"]
    STATUS_ORDER = ["处理中", "已签收", "已退件"]
    ACTION_RULES = {"确认签收": "已签收", "退件": "已退件"}
    NEGATIVE_ACTIONS = ["退件"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        receipt_no = str(values.get("签收单号") or "").strip()
        if find_by_field(MODULE, "签收单号", receipt_no):
            raise DomainError(f"签收单号 {receipt_no} 已存在，不得重复登记")
        bags = split_bags(values.get("样袋编号"))
        if not bags:
            raise DomainError("签收单至少要关联一袋实际样品")
        lab = str(values.get("实验室名称") or "").strip()
        delivery_type = str(values.get("送样类型") or "").strip()
        if delivery_type not in ("初送", "复送"):
            raise DomainError("送样类型只能是「初送」或「复送」")

        prior = [
            row for row in store.rows(MODULE)
            if str(row.get("实验室名称", "")).strip() == lab
            and row.get("status") == "已签收"
        ]
        if delivery_type == "复送":
            linked = str(values.get("关联签收单") or "").strip()
            source = find_by_field(MODULE, "签收单号", linked) if linked else None
            if source is None or str(source.get("实验室名称", "")).strip() != lab:
                raise DomainError("复送必须填写本实验室此前已签收的关联签收单号")
            source_bags = set(bags_of_receipt(source))
            new_bags = set(bags)
            extra = sorted(new_bags - source_bags)
            if extra:
                raise DomainError(
                    f"同一实验室复送不能额外增加实际样品，新增样袋：{'、'.join(extra)}"
                )
            if source_bags != new_bags:
                raise DomainError("复送样袋必须与关联签收单完全一致，不得缺袋或换袋")
        elif prior and not (set(bags) - {b for row in prior for b in bags_of_receipt(row)}):
            # 全部样袋该实验室都签收过，应走复送流程。
            raise DomainError(
                f"实验室 {lab} 已签收过该批样袋，再次送样请按「复送」登记并关联原签收单"
            )

        normalized = dict(values)
        normalized["样袋编号"] = "、".join(bags)
        normalized["退件去向"] = str(values.get("退件去向") or "")
        return super()._create_entry(normalized)

    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = find_row(MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "退件":
            if entry["status"] == "已退件":
                return None, "该签收单已退件，不能重复退件"
            detail = parse_remark(remark)
            destination = str(detail.get("退件去向") or remark or "").strip()
            if not destination:
                return None, "退件必须在备注中写明退件去向，保留实物去向凭据"
            entry["退件去向"] = destination
        if action == "确认签收" and entry["status"] != "处理中":
            return None, f"当前状态为{entry['status']}，不能再确认签收"
        entry["status"] = target
        entry["pending"] = target == "处理中"
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
