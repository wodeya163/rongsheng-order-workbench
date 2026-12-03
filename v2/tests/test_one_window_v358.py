#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v3.5.8 回归：三个新建窗口统一「一窗式」（2026-12-03）

验收口径（张哥原话）：
  「将询配码项目已经订单管理模块中新增询配码项目和新增订单的操作逻辑
    调整为和新增招投标项目一致，即可以在一个窗口中导入明细、添加明细
    以及编辑明细。」

锁定内容：
  1 三个新建窗口（招投标 / 询配码 / 订单）交互一致：
    头字段 + 明细表格（添加 / 编辑 / 删除 / 清空）+ 导入… + 下载导入模板
    + 逐行导入报告 + 一次保存；明细允许留空
  2 询配码：新增 ui/code_project_dialog.py，6 字段头 + 10 列明细，
    复用 core/excelio.parse_code_item_file()；_new_code() 一次落库
  3 订单：NewOrderDialog 明细区默认展开、接入 parse_order_item_file()，
    result_spec() 始终带 items，create_from_spec() 单事务落库；
    折叠明细区不再静默丢掉已录入的行
  4 解析口径单一来源：ui/one_window_items.py 提供三窗口共用的数值格式化、
    文件过滤与导入报告；build_v2.py 补两个 hidden-import
  5 独立「录入 / 导入明细」动作全部保留，供已建单据补录；导航标签与顺序不变
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (QApplication, QDialogButtonBox,  # noqa: E402
                               QPushButton, QTableWidgetItem)

from v2 import __version__                                    # noqa: E402
from v2.core import excelio                                   # noqa: E402
from v2.core import fields as fdefs                           # noqa: E402
from v2.core import order_fields as ofdefs                    # noqa: E402
from v2.core.db import Database                               # noqa: E402
from v2.domains import BidService, OrderService, PartCodeService  # noqa: E402
from v2.ui import dialogs, theme                              # noqa: E402
from v2.ui.code_project_dialog import HEADERS as CODE_HEADERS  # noqa: E402
from v2.ui.main_window_v2 import ACTION_GROUPS, MainWindowV2  # noqa: E402
from v2.ui.panels.common import find_action                   # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

CODE_MATRIX = [
    fdefs.headers(),
    fdefs.sample_row(),
    ["U形波纹管（询价名）", "SP-300-U", "WL-009911", "U形波纹补偿器",
     "套", 4980.0, "DN300 70B125-2002，3 波", 20, "虚值仅统计", "法兰连接"],
]
ORDER_MATRIX = [
    ["2026 年物资明细表", "", "", "", "", ""],
    ["物资名称", "规格", "单位", "数量", "单价", "总价"],
    ["耐磨弯头", "DN250", "件", 3, 1850, 5550],
    ["波纹补偿器", "DN300", "套", 2, 4980, 9960],
]


def _group(key):
    return next(g for g in ACTION_GROUPS if g[1] == key)


def _first_tip(key):
    return _group(key)[2][0][3]


class VersionTest(unittest.TestCase):
    def test_01_version_is_358(self):
        self.assertEqual(__version__, "3.5.10")
        info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn("(3, 5, 10, 0)", info)
        self.assertIn("'3.5.10.0'", info)


class WiringTest(unittest.TestCase):
    """源码接线：单一数据源、hidden-import、导航文案"""

    def test_02_new_code_uses_one_window_dialog(self):
        src = (ROOT / "v2/ui/panels/bid_code_actions.py").read_text(encoding="utf-8")
        seg = src[src.index("def _new_code"):src.index("def _add_code_item")]
        self.assertIn("dialogs.NewCodeProjectDialog(self, self.db)", seg)
        self.assertNotIn("dialogs.ask(", seg)
        self.assertIn("self.codes.create_project(**spec[\"project\"])", seg)
        self.assertIn("add_items_bulk(", seg)
        self.assertIn("dlg.exec() != QDialog.Accepted", seg)

    def test_03_new_order_keeps_single_transaction(self):
        src = (ROOT / "v2/ui/panels/order_actions.py").read_text(encoding="utf-8")
        seg = src[src.index("def _new_order"):src.index("def _add_order")]
        self.assertIn("v3.5.8", seg)
        self.assertIn("dialogs.NewOrderDialog(self, self.db)", seg)
        self.assertIn("create_from_spec(", seg)
        self.assertIn("allow_empty_items=True", seg)

    def test_04_dialogs_reexports_and_shared_helpers(self):
        src = (ROOT / "v2/ui/dialogs.py").read_text(encoding="utf-8")
        self.assertIn("from .code_project_dialog import NewCodeProjectDialog", src)
        self.assertIn("from .one_window_items import", src)
        self.assertIn("excelio.parse_order_item_file(path)", src)
        self.assertIn("ok_text=\"创建订单并保存明细\"", src)
        code = (ROOT / "v2/ui/code_project_dialog.py").read_text(encoding="utf-8")
        self.assertIn("excelio.parse_code_item_file(path)", code)
        self.assertIn("fdefs.headers()", code)
        self.assertNotIn("TEMPLATES[", code)
        shared = (ROOT / "v2/ui/one_window_items.py").read_text(encoding="utf-8")
        for name in ("fmt_number", "parse_number", "import_report_lines", "report_brief"):
            self.assertIn(f"def {name}", shared)

    def test_05_build_hidden_imports(self):
        src = (ROOT / "build_v2.py").read_text(encoding="utf-8")
        self.assertIn('"v2.ui.code_project_dialog"', src)
        self.assertIn('"v2.ui.one_window_items"', src)

    def test_06_nav_labels_and_tooltips(self):
        self.assertEqual(_group("bids")[2][0][1], "_new_bid")
        self.assertEqual(_group("codes")[2][0][1], "_new_code")
        self.assertEqual(_group("orders")[2][0][1], "_new_order")
        for key in ("bids", "codes", "orders"):
            with self.subTest(view=key):
                self.assertIn("一窗", _first_tip(key))
        # 补录入口与名称不变
        self.assertEqual(find_action("_import_code_items", "codes")[0], "导入配码明细")
        self.assertEqual(find_action("_import_order_items", "orders")[0], "导入订单明细")


class CodeDialogTest(unittest.TestCase):
    """新建询配码项目：项目头 + 10 列明细"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.apply_theme(cls.app)
        cls._notify = theme.notify
        cls.notices = []
        theme.notify = lambda *a, **k: cls.notices.append((a, k))

    @classmethod
    def tearDownClass(cls):
        theme.notify = cls._notify

    def setUp(self):
        self.db = Database(":memory:")
        self.db.init_schema()
        self.addCleanup(self.db.close)
        self.tmp = tempfile.mkdtemp(prefix="v358code_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.notices.clear()
        self.d = dialogs.NewCodeProjectDialog(None, self.db)
        self.addCleanup(self.d.close)

    def _write(self, name, matrix):
        p = str(Path(self.tmp) / name)
        excelio.export_workbook(p, {"明细": (matrix[0], matrix[1:])})
        return p

    def _set_row(self, r, vals):
        for c, text in enumerate(vals):
            self.d.table.setItem(r, c, QTableWidgetItem(str(text)))

    def test_07_window_shape(self):
        self.assertEqual(self.d.windowTitle(), "新建询配码项目")
        self.assertEqual(self.d.table.columnCount(), 10)
        self.assertEqual(CODE_HEADERS, fdefs.headers())
        self.assertEqual([self.d.table.horizontalHeaderItem(i).text()
                          for i in range(10)], CODE_HEADERS)
        self.assertEqual(self.d.table.rowCount(), 3)
        self.assertTrue(all(not self.d._text(r, c)
                            for r in range(3) for c in range(10)))
        self.assertEqual(self.d.edit_version.text(), "V1")
        self.assertEqual(self.d.edit_owner.text(), "张哥")
        buttons = [b.text() for b in self.d.findChildren(QPushButton)]
        for label in ("＋ 添加明细行", "删除选中行", "清空明细",
                      "导入询配码明细…", "下载导入模板"):
            self.assertIn(label, buttons)

    def test_08_manual_items_and_defaults(self):
        self.d.edit_name.setText("沈西热电磨煤机备件询配码")
        self.d.edit_customer.setText("示例客户A")
        self._set_row(0, ["", "", "", "耐磨弯头", "", 1850, "", 12, "", ""])
        self._set_row(1, ["90°弯头（询价名）", "", "", "", "", "", "", 0, "", ""])
        spec = self.d.result_spec()
        self.assertEqual(spec["project"]["project_name"], "沈西热电磨煤机备件询配码")
        self.assertEqual(spec["project"]["customer"], "示例客户A")
        self.assertEqual(len(spec["items"]), 2)
        self.assertEqual(set(spec["items"][0]), set(fdefs.CODE_ITEM_KEYS))
        self.assertEqual(spec["items"][0]["item_name"], "耐磨弯头")
        self.assertEqual(spec["items"][0]["unit"], "件")
        self.assertEqual(spec["items"][0]["qty_reference"], 12.0)
        self.assertEqual(spec["items"][0]["factory_price"], 1850.0)
        self.assertEqual(spec["items"][1]["item_name"], "90°弯头（询价名）",
                         "只填询价名称时自动兜底")
        self.assertEqual(spec["items"][1]["qty_reference"], 0.0,
                         "虚值允许 0，不做 >0 校验")

    def test_09_validate_zero_items_and_bad_rows(self):
        self.d.edit_name.setText("只建项目头")
        self.d._validate()
        self.assertIsNotNone(self.d.result)
        self.assertEqual(self.d.result["items"], [])
        self.d.result = None
        self.d.edit_name.clear()
        self.d._validate()
        self.assertIsNone(self.d.result, "项目名称必填")
        self.d.edit_name.setText("坏行校验")
        self._set_row(0, ["", "", "", "", "", "", "", 1, "", ""])
        self.d._validate()
        self.assertIsNone(self.d.result)
        self.assertIn("物料名称", "\n".join(str(a) for a, _ in self.notices))

    def test_10_import_10_column_file(self):
        p = self._write("配码明细.csv", CODE_MATRIX)
        self.d.edit_name.setText("一窗导入")
        self.d._load(p)
        self.assertEqual(len(self.d.report["items"]), 2)
        self.assertEqual(self.d.table.rowCount(), 2, "导入前清掉空白待录行")
        self.assertEqual(self.d._text(0, 3), "耐磨弯头")
        self.assertEqual(self.d._text(1, 3), "U形波纹补偿器")
        self.assertIn("有效 2 行", self.d.summary.text())
        self.d._validate()
        self.assertEqual(len(self.d.result["items"]), 2)
        self.assertEqual(self.d.result["items"][1]["qty_reference"], 20.0)
        self.assertEqual(self.d.result["report"]["matched"], self.d.report["matched"])

    def test_11_import_then_manual_accumulates(self):
        self.d.edit_name.setText("导入后手工补录")
        self.d._load(self._write("配码明细.csv", CODE_MATRIX))
        self.d._append_row()
        r = self.d.table.rowCount() - 1
        self._set_row(r, ["", "", "", "手工补录", "件", 100, "", 5, "", ""])
        self.d._validate()
        self.assertEqual([i["item_name"] for i in self.d.result["items"]][-1],
                         "手工补录")

    def test_12_clear_and_template(self):
        self.d._load(self._write("配码明细.csv", CODE_MATRIX))
        self.d._clear_rows()
        self.assertEqual(self.d.table.rowCount(), 0)
        self.assertIsNone(self.d.report)
        out = str(Path(self.tmp) / "模板.xlsx")
        with patch.object(theme, "pick_path", return_value=out), \
             patch.object(theme, "notify"):
            self.d._download_template()
        rep = excelio.parse_code_item_file(out)
        self.assertEqual(len(rep["items"]), 1)


class OrderDialogTest(unittest.TestCase):
    """新建订单：订单头 + 9 列明细，默认展开"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.apply_theme(cls.app)
        cls._notify = theme.notify
        cls.notices = []
        theme.notify = lambda *a, **k: cls.notices.append((a, k))

    @classmethod
    def tearDownClass(cls):
        theme.notify = cls._notify

    def setUp(self):
        self.db = Database(":memory:")
        self.db.init_schema()
        self.addCleanup(self.db.close)
        self.tmp = tempfile.mkdtemp(prefix="v358order_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.notices.clear()
        self.d = dialogs.NewOrderDialog(None, self.db)
        self.addCleanup(self.d.close)

    def _write(self, name, matrix):
        p = str(Path(self.tmp) / name)
        excelio.export_workbook(p, {"明细": (matrix[0], matrix[1:])})
        return p

    def test_13_window_shape_and_default_expanded(self):
        self.assertEqual(self.d.windowTitle(), "新建订单")
        self.assertTrue(self.d.items_box.isChecked(), "明细区默认展开")
        self.assertTrue(self.d.items_content.isVisibleTo(self.d.items_box))
        self.assertEqual(self.d.table.objectName(), "ResultTable")
        self.assertEqual(self.d.table.columnCount(), 9)
        self.assertEqual(self.d.table.rowCount(), 3)
        box = self.d.findChild(QDialogButtonBox)
        ok = next(b for b in box.buttons() if b.objectName() == "Primary")
        self.assertEqual(ok.text(), "创建订单并保存明细")
        buttons = [b.text() for b in self.d.findChildren(QPushButton)]
        for label in ("＋ 添加明细行", "删除选中行", "清空明细",
                      "导入订单明细…", "下载导入模板"):
            self.assertIn(label, buttons)

    def test_14_manual_items_and_zero_items(self):
        self.d.table.item(0, 1).setText("耐磨弯头")
        self.d.table.item(0, 5).setText("7.5")
        self.d.table.item(0, 6).setText("1850")
        spec = self.d.result_spec()
        self.assertEqual(len(spec["items"]), 1)
        self.assertEqual(spec["items"][0]["qty_ordered"], 7.5)
        self.assertIsNone(spec["items"][0]["amount"], "总价留空自动算")
        self.assertEqual(spec["status"], "已确认")
        self.d._validate()
        self.assertEqual(self.d._spec["items"][0]["item_name"], "耐磨弯头")
        d0 = dialogs.NewOrderDialog(None, self.db)
        self.addCleanup(d0.close)
        self.assertEqual(d0.result_spec()["items"], [])
        d0._validate()
        self.assertEqual(d0.result_spec()["items"], [], "0 明细仍可只建头")

    def test_15_import_file_with_preamble(self):
        p = self._write("订单明细.csv", ORDER_MATRIX)
        self.d._load(p)
        self.assertEqual(self.d.report["header_row"], 2)
        self.assertEqual(self.d.table.rowCount(), 2)
        self.assertEqual(self.d._text(0, 1), "耐磨弯头")
        self.assertEqual(self.d._text(0, 5), "3")
        self.assertIn("表头第 2 行", self.d.summary.text())
        self.d._validate()
        items = self.d.result_spec()["items"]
        self.assertEqual(len(items), 2)
        self.assertEqual(items[1]["qty_ordered"], 2.0)
        self.assertEqual(items[1]["amount"], 9960.0)

    def test_16_import_plus_manual_and_collapse_keeps_rows(self):
        self.d._load(self._write("订单明细.csv", ORDER_MATRIX))
        self.d._append_row()
        r = self.d.table.rowCount() - 1
        self.d.table.setItem(r, 1, QTableWidgetItem("手工补录"))
        self.d.table.setItem(r, 5, QTableWidgetItem("6"))
        self.d.items_box.setChecked(False)       # 折叠只是隐藏，不丢数据
        self.assertEqual(len(self.d.result_spec()["items"]), 3)
        self.assertEqual(self.d.result_spec()["items"][-1]["item_name"], "手工补录")
        self.d._clear_rows()
        self.assertEqual(self.d.table.rowCount(), 0)
        self.assertIsNone(self.d.report)

    def test_17_template(self):
        out = str(Path(self.tmp) / "订单明细模板.xlsx")
        with patch.object(theme, "pick_path", return_value=out), \
             patch.object(theme, "notify"):
            self.d._download_template()
        rep = excelio.parse_order_item_file(out)
        self.assertEqual(rep["header_row"], 1)
        self.assertEqual(len(rep["items"]), 2)


class EndToEndTest(unittest.TestCase):
    """主窗口：一次落库 / 取消 / 坏行容错 / 补录入口保留"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.apply_theme(cls.app)
        cls._notify = theme.notify
        cls.notices = []
        theme.notify = lambda *a, **k: cls.notices.append((a, k))

    @classmethod
    def tearDownClass(cls):
        theme.notify = cls._notify

    def setUp(self):
        self.db = Database(":memory:")
        self.db.init_schema()
        self.addCleanup(self.db.close)
        self.w = MainWindowV2(self.db)
        self.addCleanup(self.w.close)
        self.notices.clear()

    @staticmethod
    def _fake(spec, accepted=True):
        class Fake:
            def __init__(self, parent, db):
                self.result = spec if accepted else None
                self._spec = spec

            def exec(self):
                return 1 if accepted else 0

            def result_spec(self):
                return self._spec

        return Fake

    def test_18_new_code_creates_project_and_items_in_one_go(self):
        spec = {
            "project": {"project_name": "一窗式配码", "customer": "示例客户A",
                        "file_path": "", "version": "V2", "owner": "张哥",
                        "remark": ""},
            "items": [
                {"inquiry_item_name": "", "goods_code": "", "material_code": "",
                 "item_name": "耐磨弯头", "unit": "件", "factory_price": 1850.0,
                 "item_detail": "DN250", "qty_reference": 12.0, "remark": "",
                 "tech_requirement": ""},
                {"inquiry_item_name": "", "goods_code": "", "material_code": "",
                 "item_name": "U形波纹补偿器", "unit": "套",
                 "factory_price": 4980.0, "item_detail": "DN300",
                 "qty_reference": 20.0, "remark": "", "tech_requirement": ""},
            ],
        }
        with patch.object(dialogs, "NewCodeProjectDialog", self._fake(spec)):
            msg = self.w._new_code()
        self.assertIn("询配码明细 2/2 行", msg)
        p = self.db.query_one("SELECT * FROM code_projects")
        self.assertEqual(p["project_name"], "一窗式配码")
        self.assertEqual(p["version"], "V2")
        rows = PartCodeService(self.db).list_items(p["id"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(float(r["qty_reference"] or 0) for r in rows), 32.0)

    def test_19_new_code_cancel_creates_nothing(self):
        with patch.object(dialogs, "NewCodeProjectDialog",
                          self._fake({}, accepted=False)):
            self.assertIsNone(self.w._new_code())
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM code_projects"), 0)

    def test_20_new_code_bad_row_keeps_project_and_good_rows(self):
        good = {"inquiry_item_name": "", "goods_code": "", "material_code": "",
                "item_name": "正常行", "unit": "件", "factory_price": 0.0,
                "item_detail": "", "qty_reference": 1.0, "remark": "",
                "tech_requirement": ""}
        bad = dict(good, item_name="")
        spec = {"project": {"project_name": "坏行容错", "customer": "",
                            "file_path": "", "version": "V1", "owner": "",
                            "remark": ""},
                "items": [good, bad]}
        with patch.object(dialogs, "NewCodeProjectDialog", self._fake(spec)):
            msg = self.w._new_code()
        self.assertIn("1/2 行", msg)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM code_projects"), 1)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM code_items"), 1)
        self.assertTrue(self.notices, "坏行要告警")

    def test_21_new_order_creates_head_and_items_in_one_go(self):
        spec = {
            "project_no": "V358-001", "customer": "示例客户A", "order_source": "",
            "order_type": "外部订单", "status": "已确认", "amount_total": "",
            "required_date": "", "item_qty_total": "", "erp_order_no": "",
            "order_date": "2026-12-03", "owner": "张哥", "remark": "",
            "source_code_project_id": None, "source_bid_project_id": None,
            "items": [
                {"item_code": "", "item_name": "耐磨弯头", "production_name": "",
                 "spec": "DN250", "unit": "件", "qty_ordered": 3.0,
                 "unit_price": 1850.0, "amount": None, "param_desc": ""},
                {"item_code": "", "item_name": "波纹补偿器", "production_name": "",
                 "spec": "DN300", "unit": "套", "qty_ordered": 2.0,
                 "unit_price": 4980.0, "amount": None, "param_desc": ""},
            ],
        }
        with patch.object(dialogs, "NewOrderDialog", self._fake(spec)):
            msg = self.w._new_order()
        self.assertIn("新建 DD-", msg)
        o = self.db.query_one("SELECT * FROM orders")
        self.assertEqual(o["project_no"], "V358-001")
        self.assertEqual(len(OrderService(self.db).list_items(o["id"])), 2)
        self.assertEqual(float(o["amount_total"]), 15510.0)
        self.assertEqual(float(o["item_qty_total"]), 2.0)

    def test_22_new_order_zero_items_still_creates_head(self):
        spec = {"project_no": "V358-EMPTY", "customer": "", "order_source": "",
                "order_type": "外部订单", "status": "已确认", "amount_total": "",
                "required_date": "", "item_qty_total": "", "erp_order_no": "",
                "order_date": "2026-12-03", "owner": "", "remark": "",
                "source_code_project_id": None, "source_bid_project_id": None,
                "items": []}
        with patch.object(dialogs, "NewOrderDialog", self._fake(spec)):
            msg = self.w._new_order()
        self.assertIn("明细待录入", msg)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM orders"), 1)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM order_items"), 0)

    def test_23_standalone_actions_and_three_first_entries_kept(self):
        for fn in ("_add_code_item", "_import_code_items", "_add_order_items",
                   "_import_order_items", "_new_bid"):
            self.assertTrue(callable(getattr(self.w, fn)))
        self.assertTrue(hasattr(dialogs, "ImportCodeItemsDialog"))
        self.assertTrue(hasattr(dialogs, "ImportOrderItemsDialog"))
        self.assertEqual(_group("bids")[2][0][0], "新增招标项目")
        self.assertEqual(_group("codes")[2][0][0], "新增询配码项目")
        self.assertEqual(_group("orders")[2][0][0], "新增订单")
        self.assertTrue(callable(BidService(self.db).summary))


if __name__ == "__main__":
    unittest.main(verbosity=2)
