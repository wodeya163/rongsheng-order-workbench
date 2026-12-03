#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
项目来源输入控件（v3.5.10 · 2026-12-03）

交互契约与 v3.4.2 CustomerComboBox / v3.4.5 PartyComboBox 完全一致：
  · 可编辑下拉 + QCompleter(MatchContains)：输入关键字即时过滤候选；
  · 预设四值固定在前，手输过的新来源由 core/project_sources 自动累积；
  · 手输任意新值按原文落库，不会污染字典表（NoInsert）；
  · 兼容 QLineEdit 的 text() / setText() / clear()，表单取值代码一行不用改。

新建招投标项目 / 新建询配码项目两个窗口共用这一个控件。
"""
from typing import Any, Optional

from ..core import project_sources as ps
from .customerfield import CustomerComboBox, db_from_parent


class ProjectSourceComboBox(CustomerComboBox):
    """项目来源：预设 + 历史候选 + 关键字包含匹配 + 自由新输"""

    def __init__(self, parent=None, db=None, value: str = ""):
        # names 显式传入 → 基类不会误去查客户名称表
        super().__init__(parent=parent, db=None, value="",
                         names=ps.all_project_sources(db or db_from_parent(parent)))
        self.lineEdit().setPlaceholderText(ps.HINT)
        self.setToolTip(ps.TIP)
        if value:
            self.setText(value)

    def source_value(self) -> str:
        """入库取值：占位提示 / 纯空格统一落空串"""
        return ps.source_value(self.text())

    def reload_from_db(self, db: Optional[Any] = None) -> None:
        """项目台账更新后手动刷新候选（每次新建窗口会自动收，一般不必调用）"""
        self.reload(ps.all_project_sources(db or db_from_parent(self.parent())))
