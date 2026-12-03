#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
新建询配码项目 · 一窗式（v3.5.8 · 2026-12-03）

张哥原话：「将询配码项目已经订单管理模块中新增询配码项目和新增订单的操作逻辑
调整为和新增招投标项目一致，即可以在一个窗口中导入明细、添加明细以及编辑明细」。

旧链路：`_new_code()` → `dialogs.ask()` 六字段表单 → 只建项目头 →
回到主界面选中项目 → 再点「录入询配码明细」逐条录 / 「导入配码明细」选项目选文件。

新链路（与 v2/ui/bid_project_dialog.py 同构）：
    ① 项目头 7 字段（项目名称 / 客户名称 / 项目来源 / 询配码文件路径 / 版本 / 负责人 / 备注）
    ② 10 列可编辑明细表（core/fields.py 单一来源，双击单元格改）
       工具条：添加明细行 / 删除选中行 / 清空明细 / 导入询配码明细… / 下载导入模板
    ③ 「创建项目并保存明细」→ 主窗口一次 create_project + 明细批量落库

架构边界：
    ★ 窗口只【收集】数据，result_spec() 交服务层落库，不碰数据库；
      异常由主窗口 `_run()` 统一兜底，测试可脱离窗口直接验口径。
    ★ 明细解析复用 `core/excelio.parse_code_item_file()`（10 列标准表头 +
      别名识别 + 逐行报告），与独立「导入配码明细」向导同一套口径，
      绝不在这里另写一份列名映射。
    ★ qty_reference（参考数量）是虚值、factory_price（厂家价格）只是询价信息，
      两者都不参与订单数量与金额；本窗口不做任何「>0」限制。
    ★ 10 列之外的历史兼容字段（规格/材质/执行标准/图号）仍由独立导入向导写入；
      若文件里出现这些列，本窗口在导入报告里显式提示，不静默吞掉。
"""
from typing import Any, Dict, List, Optional

from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout,
)

from ..core import excelio
from ..core import fields as fdefs
from . import theme
from .base_dialog import ThemedDialog
from .customerfield import CustomerComboBox
from .projectsourcefield import ProjectSourceComboBox
from .one_window_items import (FILE_FILTERS, fmt_number, import_report_lines,
                               parse_number, report_brief)

HEADERS = fdefs.headers()                       # 10 列，顺序由 core/fields.py 定
KEYS = list(fdefs.CODE_ITEM_KEYS)
COL_INQUIRY, COL_GOODS, COL_MATERIAL_CODE, COL_NAME = 0, 1, 2, 3
COL_UNIT, COL_PRICE, COL_DETAIL, COL_QTY, COL_REMARK, COL_TECH = 4, 5, 6, 7, 8, 9
NUMERIC_COLS = {COL_PRICE, COL_QTY}
LEGACY_HINT = ("旧模板中的「规格 / 材质 / 执行标准 / 图号」是历史兼容列，"
               "本窗口只显示 10 列主字段；这些列请改用「导入配码明细」补录入口写入。")


class NewCodeProjectDialog(ThemedDialog):
    """一窗完成「项目头 + 询配码明细」；result 为 result_spec() 的结果字典。"""

    def __init__(self, parent, db):
        super().__init__(
            parent, "新建询配码项目",
            "一窗完成：填项目头 → 手工录入询配码明细或直接导入文件 → 一次保存",
            width=1240, height=800)
        self.db = db
        self.result: Optional[Dict[str, Any]] = None
        self.report: Optional[Dict[str, Any]] = None
        v = self.body_layout

        # ── ① 项目头 ────────────────────────────────────────
        head = QLabel("项目头 · 7 字段（仅项目名称必填）")
        head.setObjectName("SectionTitle")
        v.addWidget(head)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        for c in (1, 3, 5):
            grid.setColumnStretch(c, 1)

        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("如：沈西热电磨煤机备件询配码")
        self.edit_customer = CustomerComboBox(parent=self, db=db)
        # v3.5.10：项目来源可下拉选，也可直接手输（预设 + 历史候选自动累积）
        self.edit_source = ProjectSourceComboBox(parent=self, db=db)
        self.edit_path = QLineEdit()
        self.edit_path.setPlaceholderText("询配码文件路径（可留空，也可点右侧浏览）")
        btn_path = QPushButton("浏览…")
        btn_path.clicked.connect(self._pick_code_file)
        path_box = QHBoxLayout()
        path_box.addWidget(self.edit_path, 1)
        path_box.addWidget(btn_path)
        path_wrap = QGridLayout()
        path_wrap.addLayout(path_box, 0, 0)
        self.edit_version = QLineEdit("V1")
        self.edit_owner = QLineEdit("张哥")
        self.edit_remark = QLineEdit()
        self.edit_remark.setPlaceholderText("项目备注（可留空）")

        widgets = [
            ("询配码项目名称 *", self.edit_name),
            ("客户名称", self.edit_customer),
            ("项目来源", self.edit_source),
            ("询配码文件路径", path_wrap),
            ("版本", self.edit_version),
            ("负责人", self.edit_owner),
            ("备注", self.edit_remark),
        ]
        for i, (cap, w) in enumerate(widgets):
            row, col = divmod(i, 2)
            grid.addWidget(QLabel(cap), row, col * 2)
            if isinstance(w, QGridLayout):
                grid.addLayout(w, row, col * 2 + 1)
            else:
                grid.addWidget(w, row, col * 2 + 1)
        v.addLayout(grid)

        v.addWidget(theme.label(
            "明细口径：10 列严格取自 core/fields.py；「物料名称」为唯一必填，"
            "只填「询价物料名称」时自动兜底；单位留空 = 件；参考数量是虚值、"
            "厂家价格只是询价信息，都不参与下单与排产。明细可留空，"
            "创建后仍可用「录入询配码明细 / 导入配码明细」补录。",
            "DialogHint", word_wrap=True))

        # ── ② 明细区 ────────────────────────────────────────
        items_title = QLabel("询配码明细 · 手工录入或直接导入（双击单元格编辑）")
        items_title.setObjectName("SectionTitle")
        v.addWidget(items_title)

        bar = QHBoxLayout()
        btn_add = QPushButton("＋ 添加明细行")
        btn_add.clicked.connect(lambda _=False: self._append_row())
        btn_del = QPushButton("删除选中行")
        btn_del.clicked.connect(self._remove_row)
        btn_clear = QPushButton("清空明细")
        btn_clear.clicked.connect(self._clear_rows)
        btn_import = QPushButton("导入询配码明细…")
        btn_import.setObjectName("Primary")
        btn_import.clicked.connect(self._import_file)
        btn_tpl = QPushButton("下载导入模板")
        btn_tpl.clicked.connect(self._download_template)
        for b in (btn_add, btn_del, btn_clear, btn_import, btn_tpl):
            bar.addWidget(b)
        bar.addStretch(1)
        v.addLayout(bar)

        # 先建标签：_append_row() 在构造期就会刷新计数
        self.summary = theme.label("明细 0 行 · 尚未导入文件", "DialogCount")
        self.issues = QTextEdit()

        self.table = theme.style_table(QTableWidget())
        self.table.setObjectName("CodeItemsEdit")
        self.table.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
            QAbstractItemView.AnyKeyPressed)
        self.table.setColumnCount(len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.horizontalHeader().setSectionResizeMode(
            COL_INQUIRY, QHeaderView.Stretch)
        for c, width in ((COL_GOODS, 110), (COL_MATERIAL_CODE, 110),
                         (COL_NAME, 190), (COL_UNIT, 62), (COL_PRICE, 100),
                         (COL_DETAIL, 220), (COL_QTY, 90), (COL_REMARK, 170),
                         (COL_TECH, 220)):
            self.table.setColumnWidth(c, width)
        v.addWidget(self.table, 1)
        for _ in range(3):
            self._append_row()

        v.addWidget(self.summary)
        self.issues.setReadOnly(True)
        self.issues.setPlainText("导入报告：选择文件后显示列识别与逐行校验结果。")
        self.issues.setMaximumHeight(96)
        v.addWidget(self.issues)

        self.add_buttons(ok_text="创建项目并保存明细", on_ok=self._validate)

    # ── 项目头：文件路径 ──────────────────────────────────

    def _pick_code_file(self):
        path = theme.pick_path(
            self, "选择询配码文件", mode="open",
            filters="Excel / Word / PDF (*.xlsx *.xls *.xlsm *.csv "
                    "*.docx *.doc *.pdf);;所有文件 (*.*)")
        if path:
            self.edit_path.setText(path)

    # ── 表格行 ────────────────────────────────────────────

    def _append_row(self, item: Optional[Dict[str, Any]] = None,
                    defer_refresh: bool = False):
        """追加一行；item 为 parse_code_item_file() 的明细字典时按 10 列回填"""
        r = self.table.rowCount()
        self.table.insertRow(r)
        it = item or {}
        for c, key in enumerate(KEYS):
            value = it.get(key, "")
            if key == "unit" and it and not str(value or "").strip():
                value = "件"
            text = (fmt_number(value) if c in NUMERIC_COLS else
                    "" if value is None else str(value))
            self.table.setItem(r, c, QTableWidgetItem(text))
        if not defer_refresh:
            self._refresh_count()

    def _remove_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self._refresh_count()

    def _clear_rows(self):
        self.table.setRowCount(0)
        self.report = None
        self._refresh_count()

    def _drop_empty_rows(self):
        for r in range(self.table.rowCount() - 1, -1, -1):
            if not any(self._text(r, c) for c in range(len(HEADERS))):
                self.table.removeRow(r)

    def _text(self, row: int, col: int) -> str:
        it = self.table.item(row, col)
        return it.text().strip() if it else ""

    def _refresh_count(self):
        n = sum(1 for r in range(self.table.rowCount())
                if any(self._text(r, c) for c in range(len(HEADERS))))
        tail = f" · 最近导入：{report_brief(self.report)}" if self.report else ""
        self.summary.setText(f"明细 {n} 行{tail}")

    # ── 文件导入 / 模板 ────────────────────────────────────

    def _import_file(self):
        path = theme.pick_path(self, "选择询配码明细文件", mode="open",
                               filters=FILE_FILTERS)
        if path:
            self._load(path)

    def _load(self, path: str):
        """解析文件并把有效明细【追加】到表格；可多次导入累加"""
        try:
            rep = excelio.parse_code_item_file(path)
        except Exception as exc:
            theme.notify(self, "读取失败", str(exc), kind="error")
            return
        self.report = rep
        self._drop_empty_rows()
        for it in rep["items"]:
            self._append_row(it, defer_refresh=True)
        extra: List[str] = [f"文件：{path}"]
        legacy_keys = {x["key"] for x in fdefs.LEGACY_FIELDS}
        if legacy_keys & set(rep.get("mapping") or {}):
            extra.append(LEGACY_HINT)
        self.issues.setPlainText("\n".join(
            import_report_lines(rep, label="明细", extra=extra)))
        self._refresh_count()
        if not rep["items"]:
            theme.notify(self, "未读到有效明细",
                         "表头列识别失败；详情见窗口下方导入报告。", kind="warn")

    def _download_template(self):
        path = theme.pick_path(
            self, "另存询配码明细导入模板", mode="save",
            default_name="询配码明细导入模板.xlsx",
            filters="Excel 工作簿 (*.xlsx);;CSV (*.csv)")
        if path:
            excelio.export_template(path, "code_item")
            theme.notify(self, "模板已生成", f"已保存：{path}")

    # ── 收集与校验 ────────────────────────────────────────

    def _collect_items(self):
        """10 列表格 → PartCodeService.add_item 参数；返回 (明细, 错误列表)"""
        items, errors = [], []
        for r in range(self.table.rowCount()):
            cells = [self._text(r, c) for c in range(len(HEADERS))]
            if not any(cells):
                continue
            name = cells[COL_NAME] or cells[COL_INQUIRY]
            if not name:
                errors.append(f"第 {r + 1} 行：物料名称（或询价物料名称）不能为空")
            item = {key: (parse_number(cells[c]) if c in NUMERIC_COLS
                          else cells[c])
                    for c, key in enumerate(KEYS)}
            item["item_name"] = name            # 只填询价名称时自动兜底
            item["unit"] = cells[COL_UNIT] or "件"
            items.append(item)
        return items, errors

    def result_spec(self) -> Dict[str, Any]:
        """交给主窗口的纯数据：项目头 + 明细 + 最近一次导入报告摘要"""
        items, _ = self._collect_items()
        return {
            "project": {
                "project_name": self.edit_name.text().strip(),
                "customer": self.edit_customer.text().strip(),
                "project_source": self.edit_source.source_value(),
                "file_path": self.edit_path.text().strip(),
                "version": self.edit_version.text().strip() or "V1",
                "owner": self.edit_owner.text().strip(),
                "remark": self.edit_remark.text().strip(),
            },
            "items": items,
            "source": "dialog",
            "report": ({"path": self.report.get("path", ""),
                        "matched": list(self.report["matched"]),
                        "issues": list(self.report["issues"])}
                       if self.report else None),
        }

    def _validate(self):
        if not self.edit_name.text().strip():
            theme.notify(self, "缺少项目名称", "请填写「询配码项目名称」", kind="warn")
            return
        _, errors = self._collect_items()
        if errors:
            theme.notify(self, "明细填写有误", "\n".join(errors[:8]) +
                         ("\n……" if len(errors) > 8 else ""), kind="warn")
            return
        self.result = self.result_spec()
        self.accept()
