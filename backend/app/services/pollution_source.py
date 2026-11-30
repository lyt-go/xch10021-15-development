"""污染源排查领域服务：确认来源必须关联重金属送检样袋与实际深段，证据链闭环后才可纳入。

确认来源前置校验：
- 必须填写「关联样袋编号」和「关联深段」，且深段必须落在该样袋实际深段内；
- 已挂母芯污染标记、或分样处于停用待补采/已处置的，属于污染样，不能算正常证据；
- 该样袋涉及的实验室签收单必须全部处置闭环（已签收或带退件去向的已退件），
  仍在处理中的签收单先完成核验或退件，来源才能确认。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.domain import (
    active_contamination,
    bags_of_receipt,
    find_by_field,
    find_row,
    parse_number,
    split_bags,
    split_pairs,
)
from app.store import store


class PollutionSourceService(BaseModuleService):
    MODULE = "pollution_source"
    ENTITY = "排查记录"
    OPERATION_TERM = "开始排查"
    ACTION_HOLD = None
    LIST_FIELDS = ["排查区域", "污染类型", "疑似来源", "污染程度", "排查人员", "排查日期",
                   "排查状态", "关联样袋编号", "关联深段", "备注说明"]
    REQUIRED_FIELDS = ["排查区域", "污染类型", "疑似来源"]
    STATUS_ORDER = ["待排查", "排查中", "已提交", "已确认"]
    ACTION_RULES = {"开始排查": "排查中", "提交结果": "已提交", "确认来源": "已确认"}
    NEGATIVE_ACTIONS = []

    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        if action != "确认来源":
            return super()._run_action(entry_id, action, remark)

        entry = find_row(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        bags = split_bags(entry.get("关联样袋编号"))
        if not bags:
            return None, "确认来源前必须关联重金属送检样袋编号"
        pairs = split_pairs(entry.get("关联深段"), "关联深段")
        if not pairs:
            return None, "确认来源前必须填写关联深段（格式如 0-20cm）"

        for bag in bags:
            aliquot = find_by_field("core_aliquot", "样袋编号", bag)
            if aliquot is None:
                return None, f"样袋 {bag} 不在柱芯分样清单中，无法作为排查证据"
            if str(aliquot.get("化验用途", "")).strip() != "重金属送检":
                return None, f"样袋 {bag} 化验用途为「{aliquot.get('化验用途')}」，确认来源须使用重金属送检样袋"
            start = parse_number(aliquot.get("起深度cm"), "起深度cm")
            end = parse_number(aliquot.get("止深度cm"), "止深度cm")
            for pair in pairs:
                if pair[0] < start or pair[1] > end or pair[0] >= pair[1]:
                    return None, (
                        f"关联深段 {pair[0]}-{pair[1]}cm 超出样袋 {bag} 实际深段 "
                        f"{start}-{end}cm，请核对实际深段后再确认"
                    )
            marker = active_contamination(bag, start, end)
            if marker or aliquot.get("status") in ("停用待补采", "已处置"):
                reason = f"已挂母芯污染标记（标记单 {marker['id']}）" if marker else f"分样状态为{aliquot.get('status')}"
                return None, (
                    f"样袋 {bag} {reason}，属于污染样，不能算进正常证据；"
                    "请先完成退件或污染处置、改凭补采样确认"
                )
            open_receipts = [
                receipt for receipt in store.rows("lab_receipt")
                if bag in bags_of_receipt(receipt) and receipt.get("status") == "处理中"
            ]
            if open_receipts:
                return None, (
                    f"样袋 {bag} 尚有签收单 "
                    f"{'、'.join(str(r.get('签收单号')) for r in open_receipts)} 处理中，"
                    "请先完成签收核验或退件（保留去向）后再确认来源"
                )
            returned = [
                receipt for receipt in store.rows("lab_receipt")
                if bag in bags_of_receipt(receipt) and receipt.get("status") == "已退件"
            ]
            missing = [str(r.get("签收单号")) for r in returned if not str(r.get("退件去向") or "").strip()]
            if missing:
                return None, f"退件签收单 {'、'.join(missing)} 缺少退件去向，证据链不完整"

        entry["status"] = self.ACTION_RULES[action]
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, "排查记录已确认来源"
