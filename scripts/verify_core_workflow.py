#!/usr/bin/env python3
"""柱芯分样领域规则端到端核对脚本。

用法：
  WORKBENCH_DB=/tmp/verify_core.sqlite3 python3 -I verify_core_workflow.py

脚本使用独立的临时数据库，按下列顺序核对业务凭据与校验：
1. 种子数据：C8 母芯 30cm、0-20/20-30 两段分样、两个实验室处理中的签收单；
2. 分样规则：同用途深段重叠拒绝、端点相接允许、越过母芯实取长度拒绝；
3. 签收规则：同实验室复送不得加袋、退件无去向拒绝、退件留去向受理；
4. 迟到污染标记：C8 20-30cm 深段停用补采，0-20cm 深段不受影响；
5. 排查确认：处理中签收单/污染分样拦截，退件与处置闭环后正常证据可确认来源。
"""
from __future__ import annotations

import os
import sys
import tempfile

# 必须在导入应用代码前指定独立数据库，避免碰到开发库。
_tmp = tempfile.mkdtemp(prefix="core_verify_")
os.environ["WORKBENCH_DB"] = os.path.join(_tmp, "verify.sqlite3")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services import SERVICES  # noqa: E402
from app.services.domain import DomainError  # noqa: E402

failures: list[str] = []
passed = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global passed
    if ok:
        passed += 1
        print(f"  ✓ {label}")
    else:
        failures.append(f"{label} {detail}".strip())
        print(f"  ✗ {label} {detail}")


def create(service, values: dict):
    """登记类领域错误在服务层抛出、由路由层转成回执，脚本在此模拟路由处理。"""
    try:
        return service.create_entry(values)
    except DomainError as exc:
        return None, str(exc)


def expect_fail(label: str, result) -> None:
    entry, message = result
    check(label, entry is None and bool(message), f"意外成功：{entry}")


def expect_ok(label: str, result) -> dict:
    entry, message = result
    check(label, entry is not None, message)
    return entry or {}


core_svc = SERVICES["sediment_core"]
aliquot_svc = SERVICES["core_aliquot"]
receipt_svc = SERVICES["lab_receipt"]
contam_svc = SERVICES["core_contamination"]
pollution_svc = SERVICES["pollution_source"]

print("== 1. 种子场景：C8 母芯与两段分样、两个实验室处理中签收 ==")
cores, _ = core_svc.list_entries(size=100)
c8 = next(r for r in cores if r["柱芯编号"] == "C8")
check("C8 母芯实取长度 30cm", c8["实取长度cm"] == "30")
aliquots, _ = aliquot_svc.list_entries(size=100)
a01 = next(r for r in aliquots if r["样袋编号"] == "BAG-C8-01")
a02 = next(r for r in aliquots if r["样袋编号"] == "BAG-C8-02")
check("0-20cm 分样实际深段", a01["实际深段"] == "0-20cm" and a01["可作正常证据"] is True)
check("20-30cm 分样实际深段", a02["实际深段"] == "20-30cm")
receipts, _ = receipt_svc.list_entries(size=100)
processing = [r for r in receipts if r["样袋编号"] == "BAG-C8-02" and r["status"] == "处理中"]
check("BAG-C8-02 两个实验室签收均在处理中",
      len(processing) == 2
      and {r["实验室名称"] for r in processing} == {"黄海检测中心", "东海化验所"})

print("== 2. 分样登记：端点相接允许、重叠与越界拒绝 ==")
# 另建一支 C9 母芯（50cm）跑规则矩阵，避免扰动 C8 叙事数据。
expect_ok("登记 C9 母芯 50cm", create(core_svc, {
    "柱芯编号": "C9", "采样站点": "C9站", "采样日期": "2026-11-25",
    "实取长度cm": "50", "岩性描述": "粉砂", "保管人": "赵守样",
}))
base = {
    "母芯编号": "C9", "化验用途": "重金属送检", "分样人": "钱分样",
    "分样日期": "2026-11-25",
}
expect_ok("C9 登记 0-20cm 分样 BAG-C9-01", create(aliquot_svc, {
    **base, "分样编号": "C9-A01", "起深度cm": "0", "止深度cm": "20",
    "样袋编号": "BAG-C9-01",
}))
expect_ok("C9 端点相接登记 20-30cm 分样 BAG-C9-02", create(aliquot_svc, {
    **base, "分样编号": "C9-A02", "起深度cm": "20", "止深度cm": "30",
    "样袋编号": "BAG-C9-02",
}))
expect_fail("同用途 10-25cm 深段重叠被拒绝", create(aliquot_svc, {
    **base, "分样编号": "C9-A03", "起深度cm": "10", "止深度cm": "25",
    "样袋编号": "BAG-C9-03",
}))
expect_fail("端点 50-60 越过母芯实取长度被拒绝", create(aliquot_svc, {
    **base, "分样编号": "C9-A04", "起深度cm": "50", "止深度cm": "60",
    "样袋编号": "BAG-C9-04",
}))
expect_fail("起点 55 越过母芯实取长度被拒绝", create(aliquot_svc, {
    **base, "分样编号": "C9-A05", "起深度cm": "55", "止深度cm": "60",
    "样袋编号": "BAG-C9-05",
}))
# 不同化验用途允许同深段。
expect_ok("粒度分析用途可复用 0-20cm 深段", create(aliquot_svc, {
    **base, "分样编号": "C9-B01", "起深度cm": "0", "止深度cm": "20",
    "化验用途": "粒度分析", "样袋编号": "BAG-C9-11",
}))
expect_fail("重复样袋编号被拒绝", create(aliquot_svc, {
    **base, "分样编号": "C9-A06", "起深度cm": "30", "止深度cm": "40",
    "样袋编号": "BAG-C9-01",
}))
expect_fail("不存在的母芯被拒绝", create(aliquot_svc, {
    **base, "母芯编号": "CX", "分样编号": "CX-A01",
    "起深度cm": "0", "止深度cm": "10", "样袋编号": "BAG-CX-01",
}))

print("== 3. 实验室签收：复送不得加袋、退件须留去向 ==")
r1 = expect_ok("初送签收单 RCV-T1（黄海，BAG-C9-01）", create(receipt_svc, {
    "签收单号": "RCV-T1", "实验室名称": "黄海检测中心", "送样类型": "初送",
    "样袋编号": "BAG-C9-01", "签收人": "孙签收", "签收日期": "2026-11-26",
}))
expect_fail("复送单额外增加一袋实际样品被拒绝", create(receipt_svc, {
    "签收单号": "RCV-T2", "实验室名称": "黄海检测中心", "送样类型": "复送",
    "样袋编号": "BAG-C9-01、BAG-C9-02", "签收人": "孙签收",
    "签收日期": "2026-11-27", "关联签收单": "RCV-T1",
}))
expect_fail("复送缺少关联签收单被拒绝", create(receipt_svc, {
    "签收单号": "RCV-T3", "实验室名称": "黄海检测中心", "送样类型": "复送",
    "样袋编号": "BAG-C9-01", "签收人": "孙签收",
    "签收日期": "2026-11-27",
}))
expect_fail("复送关联他实验室签收单被拒绝", create(receipt_svc, {
    "签收单号": "RCV-T4", "实验室名称": "东海化验所", "送样类型": "复送",
    "样袋编号": "BAG-C9-01", "签收人": "李签收",
    "签收日期": "2026-11-27", "关联签收单": "RCV-T1",
}))
# 先把初送单签收，复送才有已签收来源。
expect_ok("RCV-T1 确认签收", receipt_svc.run_action(r1["id"], "确认签收"))
r2 = expect_ok("同实验室同批样袋复送 RCV-T5 受理", create(receipt_svc, {
    "签收单号": "RCV-T5", "实验室名称": "黄海检测中心", "送样类型": "复送",
    "样袋编号": "BAG-C9-01", "签收人": "孙签收", "签收日期": "2026-11-28",
    "关联签收单": "RCV-T1",
}))
expect_fail("退件未写去向被拒绝", receipt_svc.run_action(r2["id"], "退件"))
expect_ok("退件写明去向后受理并保留去向",
          receipt_svc.run_action(r2["id"], "退件", "退件去向:样品库C柜03格"))
r2_after = receipt_svc.get_entry(r2["id"])
check("退件去向已落库", r2_after["status"] == "已退件" and r2_after["退件去向"] == "样品库C柜03格")
check("退件计入异常量", r2_after["abnormal"] is True)

print("== 4. C8 迟到母芯污染标记：20-30cm 停用补采，0-20cm 继续可用 ==")
expect_fail("污染标记关联不存在样袋被拒绝", create(contam_svc, {
    "标记编号": "CTM-BAD", "母芯编号": "C8", "关联样袋编号": "BAG-NOPE",
    "污染深段": "20-30", "标记日期": "2026-11-25",
}))
m1 = expect_ok("登记 C8 迟到污染标记（BAG-C8-02，20-30cm）", create(contam_svc, {
    "标记编号": "CTM-0001", "母芯编号": "C8", "关联样袋编号": "BAG-C8-02",
    "污染深段": "20-30", "污染物类型": "重金属异常",
    "标记来源": "采样班组迟到上报", "标记日期": "2026-11-25",
}))
aliquots, _ = aliquot_svc.list_entries(size=100)
a01 = next(r for r in aliquots if r["样袋编号"] == "BAG-C8-01")
a02 = next(r for r in aliquots if r["样袋编号"] == "BAG-C8-02")
check("BAG-C8-02（20-30cm）呈现停用补采",
      a02["污染标记"] == "停用补采" and a02["status"] == "停用待补采" and a02["可作正常证据"] is False)
check("BAG-C8-01（0-20cm）不受影响、可继续使用",
      a01["污染标记"] == "正常" and a01["status"] == "待领用" and a01["可作正常证据"] is True)
expect_fail("污染分样领用被拦截", aliquot_svc.run_action(a02["id"], "领用分样"))
expect_ok("未污染深段 BAG-C8-01 可正常领用", aliquot_svc.run_action(a01["id"], "领用分样"))
expect_fail("解除标记缺少处置说明被拒绝", contam_svc.run_action(m1["id"], "解除标记"))
expect_fail("已标污染分样未处置不能确认来源（见第 5 节联动）",
            pollution_svc.run_action(1, "确认来源"))

print("== 5. 污染源排查：证据链校验与确认来源 ==")
p1 = expect_ok("登记排查记录（关联 BAG-C8-02 / 20-30cm）", create(pollution_svc, {
    "排查区域": "C8站邻近排污口", "污染类型": "重金属", "疑似来源": "沿岸电镀厂",
    "污染程度": "中度", "排查人员": "周排查", "排查日期": "2026-11-26",
    "关联样袋编号": "BAG-C8-02", "关联深段": "20-30",
}))
expect_fail("缺关联样袋不能确认来源", pollution_svc.run_action(2, "确认来源"))
p2 = expect_ok("登记排查记录（关联 BAG-C8-01 / 0-20cm）", create(pollution_svc, {
    "排查区域": "C8站邻近排污口", "污染类型": "重金属", "疑似来源": "沿岸电镀厂",
    "污染程度": "轻度", "排查人员": "周排查", "排查日期": "2026-11-26",
    "关联样袋编号": "BAG-C8-01", "关联深段": "0-20",
}))
expect_fail("BAG-C8-02 处理中签收单未闭环，确认被拦截",
            pollution_svc.run_action(p1["id"], "确认来源"))
# 单独构造一条越界深段排查记录。
p3 = expect_ok("登记深段越界排查记录（BAG-C8-01 / 10-25）", create(pollution_svc, {
    "排查区域": "C8站", "污染类型": "重金属", "疑似来源": "待查",
    "排查人员": "周排查", "排查日期": "2026-11-26",
    "关联样袋编号": "BAG-C8-01", "关联深段": "10-25",
}))
expect_fail("越界深段确认被拦截", pollution_svc.run_action(p3["id"], "确认来源"))

# 闭环 BAG-C8-02 的两张处理中签收单：一张签收、一张退件（留去向）。
rcv_open = [r for r in receipt_svc.list_entries(size=100)[0]
            if r["样袋编号"] == "BAG-C8-02" and r["status"] == "处理中"]
expect_ok("黄海 RCV-0002 确认签收", receipt_svc.run_action(rcv_open[0]["id"], "确认签收"))
expect_ok("东海 RCV-0003 退件并留去向",
          receipt_svc.run_action(rcv_open[1]["id"], "退件", "退件去向:样品库A柜11格"))
expect_fail("污染分样即使签收闭环仍不能算正常证据",
            pollution_svc.run_action(p1["id"], "确认来源"))

# 完成污染处置（无去向先拒一次），再从平行补采柱芯 C10 取替代样。
c9_02 = next(r for r in aliquot_svc.list_entries(size=100)[0] if r["样袋编号"] == "BAG-C9-02")
expect_fail("非停用分样完成处置被拒绝", aliquot_svc.run_action(c9_02["id"], "完成处置", "处置去向:X"))
expect_fail("完成处置缺少去向被拒绝", aliquot_svc.run_action(a02["id"], "完成处置"))
expect_ok("BAG-C8-02 完成处置并留去向",
          aliquot_svc.run_action(a02["id"], "完成处置", "处置去向:危废暂存柜HW-03"))
expect_fail("解除标记缺少处置说明被拒绝", contam_svc.run_action(m1["id"], "解除标记"))
expect_ok("解除 C8 污染标记（附处置说明）",
          contam_svc.run_action(m1["id"], "解除标记", "污染土已按危废处置，补采完成"))
expect_ok("登记平行补采柱芯 C10（30cm）", create(core_svc, {
    "柱芯编号": "C10", "采样站点": "C8站", "采样日期": "2026-11-28",
    "实取长度cm": "30", "岩性描述": "补采柱芯", "保管人": "赵守样",
}))
a03 = expect_ok("登记补采分样 BAG-C10-01（20-30cm，重金属送检）", create(aliquot_svc, {
    "分样编号": "C10-A01", "母芯编号": "C10", "起深度cm": "20", "止深度cm": "30",
    "化验用途": "重金属送检", "样袋编号": "BAG-C10-01",
    "分样人": "钱分样", "分样日期": "2026-11-28", "备注说明": "C8 污染处置后平行补采",
}))
r3 = expect_ok("补采样初送签收 RCV-0004 并确认", create(receipt_svc, {
    "签收单号": "RCV-0004", "实验室名称": "黄海检测中心", "送样类型": "初送",
    "样袋编号": "BAG-C10-01", "签收人": "孙签收", "签收日期": "2026-11-29",
}))
expect_ok("RCV-0004 确认签收", receipt_svc.run_action(r3["id"], "确认签收"))
# 排查员改凭补采样重新立案确认（原污染样记录保留，不直接改证据）。
p4 = expect_ok("登记补采样排查记录（BAG-C10-01 / 20-30cm）", create(pollution_svc, {
    "排查区域": "C8站邻近排污口", "污染类型": "重金属", "疑似来源": "沿岸电镀厂",
    "污染程度": "中度", "排查人员": "周排查", "排查日期": "2026-11-29",
    "关联样袋编号": "BAG-C10-01", "关联深段": "20-30",
    "备注说明": "替代已处置的 BAG-C8-02",
}))
expect_ok("补采样证据链完整，确认来源", pollution_svc.run_action(p4["id"], "确认来源"))
check("补采样排查记录已确认", pollution_svc.get_entry(p4["id"])["status"] == "已确认")
check("原污染样排查记录仍未确认", pollution_svc.get_entry(p1["id"])["status"] != "已确认")

# BAG-C8-01 链路本就干净（RCV-0001 已签收），可直接确认。
expect_ok("未受影响深段 BAG-C8-01 确认来源", pollution_svc.run_action(p2["id"], "确认来源"))
check("正常证据排查记录已确认", pollution_svc.get_entry(p2["id"])["status"] == "已确认")

print()
print(f"通过 {passed} 项，失败 {len(failures)} 项")
if failures:
    print("失败明细：")
    for item in failures:
        print(f" - {item}")
    sys.exit(1)
print("全部核对通过。")
