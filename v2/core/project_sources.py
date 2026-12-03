#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
项目来源 · 单一口径（v3.5.10 · 2026-12-03）

张哥原话：「新增招标项目填写字段增加项目来源，可直接输入，也可从下拉列表选取，
询配码项目模块的新增询配码项目填写字段也是如此」。

口径：
  · 数据库列名 `project_source`，界面统一叫「项目来源」；
    招投标项目 bid_projects / 询配码项目 code_projects 各一列，两域互不引用。
  · 预设四值复用 `core/order_fields.ORDER_SOURCES`（订单来源同一批渠道，
    不另造第二份字典表）；下拉里没有的值可以直接手输，按原文落库。
  · 手输过的新值会自动累积进下拉候选：从两张项目表现查现收，
    按出现次数降序 + 名称升序，空白 / 占位值丢弃。不建字典表、零迁移。
  · 本模块只依赖标准库 + order_fields，域层 / 界面层都能安全引用。

历史项目（补列前建的）一律留空，不猜、不回填。
"""
from typing import Any, Iterable, List, Optional

from . import order_fields as ofdefs

# 预设与「订单来源」同源，避免两处各写一份渠道清单
PROJECT_SOURCES = tuple(ofdefs.ORDER_SOURCES)
_SOURCES = ("bid_projects", "code_projects")
_PLACEHOLDERS = {"", "—", "-", "无", "n/a", "null", "none", "（未填）"}

HINT = "输入关键字检索历史项目来源，也可直接输入新来源"
TIP = ("项目来源：预设 " + " / ".join(PROJECT_SOURCES) +
       "；输入关键字即可筛选，也可直接输入新来源（下次自动进下拉）")


def clean_sources(values: Iterable[Any]) -> List[str]:
    """去空白 / 占位 / 去重，按「出现次数降序 + 名称升序」排"""
    counts: dict = {}
    for value in values:
        name = str(value or "").strip()
        if name.lower() in _PLACEHOLDERS:
            continue
        counts[name] = counts.get(name, 0) + 1
    return sorted(counts, key=lambda n: (-counts[n], n))


def collect_project_sources(db) -> List[str]:
    """从两张项目表收集历史来源；表 / 列不存在时静默跳过，绝不抛异常"""
    values: List[Any] = []
    if db is None:
        return []
    for table in _SOURCES:
        try:
            rows = db.query(f"SELECT project_source FROM {table}")
            values.extend(r["project_source"] for r in rows)
        except Exception:                                    # noqa: BLE001
            continue
    return clean_sources(values)


def all_project_sources(db=None) -> List[str]:
    """下拉候选 = 预设四值（固定在前） + 历史手输值（去重后追加）"""
    names = list(PROJECT_SOURCES)
    seen = set(names)
    for name in collect_project_sources(db):
        if name not in seen:
            names.append(name)
            seen.add(name)
    return names


def source_options(db=None, current: str = "") -> List[tuple]:
    """给 FormDialog / 编辑记录用的 [(label, value)] 选项。

    `current` 若不在候选里（例如历史库里手工写过的老值），插到最前面，
    保证可编辑 QComboBox 的 findData(default) 能命中，不会在编辑时被清空。
    """
    names = all_project_sources(db)
    cur = str(current or "").strip()
    if cur and cur not in names:
        names.insert(0, cur)
    return [("（未填）", "")] + [(n, n) for n in names]


def source_value(text: Optional[str]) -> str:
    """统一入库口径：去首尾空白，占位文本不当值"""
    value = str(text or "").strip()
    return "" if value.lower() in _PLACEHOLDERS else value
