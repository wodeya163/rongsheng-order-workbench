#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
新建招投标项目 · 一窗式（v3.5.7 · 2026-12-02）

张哥原话：「新增招标项目时应可像新增订单时可直接录入投标明细或导入投标明细，
在一个窗口中完成，不必新增招标项目后再导入投标明细」。

旧链路：`_new_bid()` → `dialogs.ask()` 六字段表单 → 只建项目头 →
回到主界面选中项目 → 再点「导入投标明细」选项目选文件。四步、两个窗口。

新链路：本窗口一次收齐
    ① 项目头 7 字段（项目名称 / 客户名称 / 项目来源 / 招标编号 / 投标日期 / 负责人 / 备注）
    ② 9 列可编辑明细表格（手工逐行录，或「导入投标明细…」从文件追加）
    ③ 点「创建项目并保存明细」→ 主窗口一次 create_project + 逐行 add_item

架构边界（沿用 dialogs.py 头注释的约定）：
    ★ 本窗口只【收集】数据，`result_spec()` 交给服务层落库，不碰数据库；
      这样异常仍由主窗口 `_run()` 统一兜，测试也能脱离窗口直接验口径。
    ★ 明细解析复用 `core/excelio.parse_bid_item_file()`（15 列真实表样 /
      旧 8 列模板通吃），与独立「导入投标明细」窗口同一套口径，
      绝不在这里另写一份列名映射。
    ★ 口径：采购预算 → purchase_price，报价系数 → quote_ratio；
      「对外报价」= purchase_price ÷ quote_ratio 只是表格里的参考列，不入库。

独立模块而不是塞进 dialogs.py：dialogs.py 已 2178 行，且本窗口需要
CustomerComboBox / DatePicker / excelio，独立出来可避免循环导入。
"""
from datetime import date
from typing import Any, Dict, List, Optional

from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout,
)
from PySide6.QtCore import Qt

from ..core import excelio
from . import theme
from .base_dialog import ThemedDialog
from .customerfield import CustomerComboBox
from .datefield import DatePicker
from .projectsourcefield import ProjectSourceComboBox

# 表格列（与 ImportBidItemsDialog.PREVIEW_HEADERS 同序，便于两处核对）
HEADERS = ["物资名称", "规格型号", "品牌/类别", "单位", "数量",
           "采购预算", "报价系数", "对外报价", "备注（特殊要求）"]
COL_PRODUCT, COL_SPEC, COL_CATEGORY, COL_UNIT, COL_QTY = 0, 1, 2, 3, 4
COL_BUDGET, COL_RATIO, COL_QUOTE, COL_REMARK = 5, 6, 7, 8

FILE_FILTERS = ("Excel / CSV（*.xlsx *.csv *.tsv）;;Excel 工作簿 (*.xlsx);;"
                "CSV / TSV (*.csv *.tsv);;所有文件 (*.*)")


def _fmt(value: Any) -> str:
    """表格显示：整数不拖 .0，浮点保留最多 4 位"""
    if value in (None, ""):
        return ""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if num == int(num):
        return str(int(num))
    return f"{num:.4f}".rstrip("0").rstrip(".")


class NewBidProjectDialog(ThemedDialog):
    """一窗完成「项目头 + 明细」；result 为 result_spec() 的结果字典。"""

    def __init__(self, parent, db):
        super().__init__(
            parent, "新建招投标项目",
            "一窗完成：填项目头 → 手工录入投标明细或直接导入文件 → 一次保存",
            width=1200, height=780)
        self.db = db
        self.result: Optional[Dict[str, Any]] = None
        self.report: Optional[Dict[str, Any]] = None
        self._updating = False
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
        self.edit_name.setPlaceholderText("如：中山粤海能源磨煤机备件采购")
        self.edit_customer = CustomerComboBox(parent=self, db=db)
        # v3.5.10：项目来源可下拉选，也可直接手输（预设 + 历史候选自动累积）
        self.edit_source = ProjectSourceComboBox(parent=self, db=db)
        self.edit_tender_no = QLineEdit()
        self.edit_tender_no.setPlaceholderText("招标编号（可留空）")
        self.edit_bid_date = DatePicker(value=date.today().isoformat())
        self.edit_owner = QLineEdit("张哥")
        self.edit_remark = QLineEdit()
        self.edit_remark.setPlaceholderText("项目备注（可留空）")

        for i, (cap, w) in enumerate((
                ("招投标项目名称 *", self.edit_name),
                ("客户名称", self.edit_customer),
                ("项目来源", self.edit_source),
                ("招标编号", self.edit_tender_no),
                ("投标日期", self.edit_bid_date),
                ("负责人", self.edit_owner),
                ("备注", self.edit_remark))):
            row, col = divmod(i, 3)
            grid.addWidget(QLabel(cap), row, col * 2)
            grid.addWidget(w, row, col * 2 + 1)
        v.addLayout(grid)

        v.addWidget(theme.label(
            "明细口径：数量是实值（>0）；采购预算 = 采购单价，报价系数 = 报价比率；"
            "「对外报价」按 采购预算 ÷ 报价系数 实时重算，只作参考、不入库。"
            "明细可留空，创建后仍可用「导入投标明细 / 录入投标明细」补录。",
            "DialogHint", word_wrap=True))

        # ── ② 明细区 ────────────────────────────────────────
        items_title = QLabel("投标明细 · 手工录入或直接导入（双击单元格编辑）")
        items_title.setObjectName("SectionTitle")
        v.addWidget(items_title)

        bar = QHBoxLayout()
        btn_add = QPushButton("＋ 添加明细行")
        # clicked 会带一个 bool；_append_row 的第一个参数是 item，必须包一层
        btn_add.clicked.connect(lambda _=False: self._append_row())
        btn_del = QPushButton("删除选中行")
        btn_del.clicked.connect(self._remove_row)
        btn_clear = QPushButton("清空明细")
        btn_clear.clicked.connect(self._clear_rows)
        btn_import = QPushButton("导入投标明细…")
        btn_import.setObjectName("Primary")
        btn_import.clicked.connect(self._import_file)
        btn_tpl = QPushButton("下载导入模板")
        btn_tpl.clicked.connect(self._download_template)
        for b in (btn_add, btn_del, btn_clear, btn_import, btn_tpl):
            bar.addWidget(b)
        bar.addStretch(1)
        v.addLayout(bar)

        # 先建这两个标签：_append_row() 在构造期就会刷新计数
        self.summary = theme.label("明细 0 行 · 尚未导入文件", "DialogCount")
        self.issues = QTextEdit()

        self.table = theme.style_table(QTableWidget())
        self.table.setObjectName("BidItemsEdit")
        self.table.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
            QAbstractItemView.AnyKeyPressed)
        self.table.setColumnCount(len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.horizontalHeader().setSectionResizeMode(
            COL_PRODUCT, QHeaderView.Stretch)
        for c, width in ((COL_SPEC, 240), (COL_CATEGORY, 110), (COL_UNIT, 62),
                         (COL_QTY, 78), (COL_BUDGET, 100), (COL_RATIO, 90),
                         (COL_QUOTE, 100), (COL_REMARK, 190)):
            self.table.setColumnWidth(c, width)
        self.table.itemChanged.connect(self._on_item_changed)
        v.addWidget(self.table, 1)
        for _ in range(3):
            self._append_row()

        v.addWidget(self.summary)
        self.issues.setReadOnly(True)
        self.issues.setPlainText("导入报告：选择文件后显示表头定位与逐行校验结果。")
        self.issues.setMaximumHeight(96)
        v.addWidget(self.issues)

        self.add_buttons(ok_text="创建项目并保存明细", on_ok=self._validate)

    # ── 表格行 ────────────────────────────────────────────

    def _append_row(self, item: Optional[Dict[str, Any]] = None, _=None,
                    defer_refresh: bool = False):
        """追加一行；item 为解析后的明细字典时按同一口径回填"""
        r = self.table.rowCount()
        self._updating = True
        try:
            self.table.insertRow(r)
            it = item or {}
            price = float(it.get("purchase_price") or 0.0)
            ratio = float(it.get("quote_ratio") or 1.0) or 1.0
            cells = [
                str(it.get("product_name") or ""),
                str(it.get("spec") or ""),
                str(it.get("category") or ""),
                str(it.get("unit") or ("件" if it else "")),
                _fmt(it.get("qty")) if it else "",
                _fmt(it.get("purchase_price")) if it else "",
                _fmt(it.get("quote_ratio")) if it else "",
                _fmt(round(price / ratio, 2)) if it else "",
                str(it.get("remark") or ""),
            ]
            for c, text in enumerate(cells):
                self.table.setItem(r, c, QTableWidgetItem(text))
            quote = self.table.item(r, COL_QUOTE)
            quote.setFlags(quote.flags() & ~Qt.ItemFlag.ItemIsEditable)
            quote.setToolTip("参考列：采购预算 ÷ 报价系数，由程序重算，不入库")
        finally:
            self._updating = False
        if not defer_refresh:
            self._refresh_count()

    def _remove_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self._refresh_count()

    def _clear_rows(self):
        self.table.setRowCount(0)
        self._refresh_count()

    def _drop_empty_rows(self):
        for r in range(self.table.rowCount() - 1, -1, -1):
            if not any(self._text(r, c) for c in range(len(HEADERS))):
                self.table.removeRow(r)

    def _text(self, row: int, col: int) -> str:
        it = self.table.item(row, col)
        return it.text().strip() if it else ""

    @staticmethod
    def _num(text: str, default: float = 0.0) -> float:
        try:
            return float(str(text).replace(",", "").replace("¥", "").strip() or default)
        except ValueError:
            return default

    def _on_item_changed(self, cell: QTableWidgetItem):
        """改了采购预算 / 报价系数就实时刷新该行的参考报价（只读列）"""
        if self._updating or cell.column() not in (COL_BUDGET, COL_RATIO):
            return
        r = cell.row()
        budget = self._num(self._text(r, COL_BUDGET))
        ratio = self._num(self._text(r, COL_RATIO), 1.0) or 1.0
        self._updating = True
        try:
            self.table.setItem(r, COL_QUOTE, QTableWidgetItem(
                _fmt(round(budget / ratio, 2))))
            quote = self.table.item(r, COL_QUOTE)
            quote.setFlags(quote.flags() & ~Qt.ItemFlag.ItemIsEditable)
        finally:
            self._updating = False

    def _recalc_quotes(self):
        """全表刷新参考列：不管用户怎么改单元格，对外报价始终 = 预算 ÷ 系数"""
        if self._updating:
            return
        self._updating = True
        try:
            for r in range(self.table.rowCount()):
                if not any(self._text(r, c) for c in range(len(HEADERS))):
                    continue
                budget = self._num(self._text(r, COL_BUDGET))
                ratio = self._num(self._text(r, COL_RATIO), 1.0) or 1.0
                cell = self.table.item(r, COL_QUOTE)
                if cell is None:
                    cell = QTableWidgetItem("")
                    self.table.setItem(r, COL_QUOTE, cell)
                cell.setText(_fmt(round(budget / ratio, 2)))
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
        finally:
            self._updating = False

    def _refresh_count(self):
        self._recalc_quotes()
        n = sum(1 for r in range(self.table.rowCount())
                if any(self._text(r, c) for c in range(len(HEADERS))))
        tail = ""
        if self.report:
            tail = (f" · 最近导入：表头第 {self.report['header_row']} 行 / "
                    f"有效 {len(self.report['items'])} 行 / "
                    f"识别列 {len(self.report['matched'])}")
        self.summary.setText(f"明细 {n} 行{tail}")

    # ── 文件导入 / 模板 ────────────────────────────────────

    def _import_file(self):
        path = theme.pick_path(self, "选择投标明细文件", mode="open",
                               filters=FILE_FILTERS)
        if path:
            self._load(path)

    def _load(self, path: str):
        """解析文件并把有效明细【追加】到表格；可多次导入累加"""
        try:
            rep = excelio.parse_bid_item_file(path)
        except Exception as exc:
            theme.notify(self, "读取失败", str(exc), kind="error")
            return
        self.report = rep
        self._drop_empty_rows()
        for it in rep["items"]:
            self._append_row(it, defer_refresh=True)
        fatal = sum(1 for i in rep["issues"] if i.get("fatal"))
        warns = len(rep["issues"]) - fatal
        lines = [f"第 {i['row']} 行 [{'跳过' if i.get('fatal') else '提示'}] "
                 f"{i['reason']}" for i in rep["issues"]]
        if rep["skipped"]:
            lines.append("已跳过列（序号 / 公式 / 占位，不入库）：" +
                         "、".join(rep["skipped"][:8]))
        if rep["ignored"]:
            lines.append("未识别列（已忽略）：" + "、".join(rep["ignored"]))
        if not rep["items"]:
            lines.append("没有有效明细行；请检查表头是否含「物资名称 / 数量」，"
                         "或用「下载导入模板」另存标准模板")
        self.issues.setPlainText("\n".join(lines) if lines else "全部数据行校验通过")
        self._refresh_count()
        if not rep["items"]:
            theme.notify(self, "未读到有效明细",
                         "表头定位或列识别失败；详情见窗口下方导入报告。", kind="warn")

    def _download_template(self):
        path = theme.pick_path(
            self, "另存投标明细导入模板", mode="save",
            default_name="投标明细导入模板.xlsx",
            filters="Excel 工作簿 (*.xlsx);;CSV (*.csv)")
        if path:
            excelio.export_template(path, "bid_item")
            theme.notify(self, "模板已生成", f"已保存：{path}")

    # ── 收集与校验 ────────────────────────────────────────

    def _collect_items(self):
        """表格 → BidService.add_item 参数；返回 (明细, 错误列表)"""
        items, errors = [], []
        for r in range(self.table.rowCount()):
            cells = [self._text(r, c) for c in range(len(HEADERS))]
            if not any(cells):
                continue
            qty = self._num(cells[COL_QTY])
            budget = self._num(cells[COL_BUDGET])
            ratio = self._num(cells[COL_RATIO], 1.0)
            if not cells[COL_PRODUCT]:
                errors.append(f"第 {r + 1} 行：物资名称不能为空")
            if qty <= 0:
                errors.append(f"第 {r + 1} 行：数量(实值)必须 > 0")
            if ratio <= 0:
                errors.append(f"第 {r + 1} 行：报价系数必须 > 0")
            items.append({
                "product_name": cells[COL_PRODUCT],
                "spec": cells[COL_SPEC],
                "category": cells[COL_CATEGORY],
                "unit": cells[COL_UNIT] or "件",
                "qty": qty,
                "purchase_price": budget,
                "quote_ratio": ratio,
                "remark": cells[COL_REMARK],
            })
        return items, errors

    def result_spec(self) -> Dict[str, Any]:
        """交给主窗口的纯数据：项目头 + 明细 + 最近一次导入报告摘要"""
        items, _ = self._collect_items()
        return {
            "project": {
                "project_name": self.edit_name.text().strip(),
                "customer": self.edit_customer.text().strip(),
                "project_source": self.edit_source.source_value(),
                "tender_no": self.edit_tender_no.text().strip(),
                "bid_date": self.edit_bid_date.text().strip(),
                "owner": self.edit_owner.text().strip(),
                "remark": self.edit_remark.text().strip(),
            },
            "items": items,
            "source": "dialog",
            "report": ({"path": self.report.get("path", ""),
                        "header_row": self.report["header_row"],
                        "matched": list(self.report["matched"]),
                        "issues": list(self.report["issues"])}
                       if self.report else None),
        }

    def _validate(self):
        if not self.edit_name.text().strip():
            theme.notify(self, "缺少项目名称", "请填写「招投标项目名称」", kind="warn")
            return
        _, errors = self._collect_items()
        if errors:
            theme.notify(self, "明细填写有误", "\n".join(errors[:8]) +
                         ("\n……" if len(errors) > 8 else ""), kind="warn")
            return
        self.result = self.result_spec()
        self.accept()
