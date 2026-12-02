#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一窗式建单 · 共用小件（v3.5.8 · 2026-12-03）

招投标项目（v3.5.7）、询配码项目、订单三处「新建窗口」都带一张可编辑明细表，
导入按钮、文件过滤、逐行诊断报告的写法必须一致，否则三个窗口会各漂移一套口径。

这里只放【纯函数】：不 import Qt、不碰数据库、不认识任何业务字段，
因此 dialogs.py / code_project_dialog.py / bid_project_dialog.py 都能安全引用。
"""
from typing import Any, Dict, Iterable, Sequence

FILE_FILTERS = ("Excel / CSV（*.xlsx *.csv *.tsv）;;Excel 工作簿 (*.xlsx);;"
                "CSV / TSV (*.csv *.tsv);;所有文件 (*.*)")


def fmt_number(value: Any) -> str:
    """表格显示：空值留空，整数不拖 .0，浮点最多 4 位"""
    if value in (None, ""):
        return ""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if num == int(num):
        return str(int(num))
    return f"{num:.4f}".rstrip("0").rstrip(".")


def parse_number(text: Any, default: float = 0.0) -> float:
    """表格文本 → float：容忍千分位、¥ 与空白"""
    try:
        return float(str(text).replace(",", "").replace("¥", "").strip() or default)
    except (TypeError, ValueError):
        return default


def import_report_lines(rep: Dict[str, Any], *, label: str = "明细",
                        extra: Iterable[str] = ()) -> Sequence[str]:
    """把 core/excelio.parse_*_file() 的报告转成窗口下方的可读文本行。

    code_item 报告没有 header_row（首行即表头），order_item / bid_item 有；
    这里统一用 get() 兼容，避免三个窗口各写一份 if。
    """
    issues = rep.get("issues") or []
    lines = [f"第 {i['row']} 行 [{'跳过' if i.get('fatal') else '提示'}] "
             f"{i['reason']}" for i in issues]
    if rep.get("skipped"):
        lines.append("已跳过列（序号 / 公式 / 占位，不入库）：" +
                     "、".join(str(x) for x in rep["skipped"][:8]))
    if rep.get("ignored"):
        lines.append("未识别列（已忽略）：" +
                     "、".join(str(x) for x in rep["ignored"]))
    for text in extra:
        lines.append(text)
    if not rep.get("items"):
        lines.append(f"没有有效{label}行；请检查表头，或用「下载导入模板」另存标准模板")
    return lines if lines else ["全部数据行校验通过"]


def report_brief(rep: Dict[str, Any]) -> str:
    """汇总标签：表头行号 / 有效行数 / 识别列数（各解析器的键按存在与否取）"""
    bits = []
    if rep.get("header_row"):
        bits.append(f"表头第 {rep['header_row']} 行")
    bits.append(f"有效 {len(rep.get('items') or [])} 行")
    if rep.get("matched") is not None:
        bits.append(f"识别列 {len(rep['matched'])}")
    return " / ".join(bits)
