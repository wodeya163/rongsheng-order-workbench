#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v3.5.7 回归：新建招投标项目一窗式 + 「编辑招投标」改名（2026-12-02）

验收口径（张哥原话）：
  「新增招标项目时应可像新增订单时可直接录入投标明细或导入投标明细，
    在一个窗口中完成，不必新增招标项目后再导入投标明细，
    同时将编辑记录更改为编辑招投标」

锁定内容：
  1 一窗式：dialogs.NewBidProjectDialog 同时收项目头 6 字段 + 9 列明细表格；
    手工录入与文件导入都落在同一张表，result_spec() 只输出服务层参数
  2 导入复用 core/excelio.parse_bid_item_file()（15 列真实表样 / 旧 8 列模板），
    不另写列名映射；逐行诊断、表头行号、跳过列都可见
  3 _new_bid() 一次 create_project + 逐行 add_item；取消不落库；
    独立「导入投标明细」入口保留（对已有项目补录）
  4 招投标分组第三项改名「编辑招投标」；导航 / 业务菜单 / 快捷栏三处同序；
    全局「单据维护」组仍叫「编辑记录」，其它视图通过 find_action 回落通用条目
  5 明细口径：采购预算 → purchase_price、报价系数 → quote_ratio；
    「对外报价」是只读参考列，不进 result_spec
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt                                  # noqa: E402
from PySide6.QtWidgets import QApplication, QTableWidgetItem  # noqa: E402

from v2 import __version__                                    # noqa: E402
from v2.core import excelio                                   # noqa: E402
from v2.core.db import Database                               # noqa: E402
from v2.domains import BidService                             # noqa: E402
from v2.ui import dialogs, theme                              # noqa: E402
from v2.ui.bid_project_dialog import HEADERS                  # noqa: E402
from v2.ui.main_window_v2 import ACTION_GROUPS, MainWindowV2 # noqa: E402
from v2.ui.panels.common import (PRIMARY_ACTIONS,            # noqa: E402
                                 find_action)

ROOT = Path(__file__).resolve().parents[2]
LEADING = ["新增招标项目", "导入投标明细", "编辑招投标"]

# 与 v3.5.5 专项同一份 15 列表样（客户 / 厂家已泛化）
MATRIX = [
    ["序号", "物资名称", "规格型号", "单位", "数量", "含税单价", "合计",
     "技术要求", "品牌/厂家", "备注\n（特殊要求）", "含税报价", "合计",
     "对外报价", "报价系数", "采购预算"],
    [1, "导向板", "导向板|200MG31.11.12.07.93；材质：Cr2021",
     "件", 15, 880, 13200, "", "示例厂家A", "", "", "", 880, 0.75, 660],
    [2, "锥形罩", "锥形罩|ZGM95K-Ⅱ，盖板 NM400",
     "套", 4, 2400, 9600, "硬度 HRC≥58", "示例厂家A", "25 天内供货",
     "", "", 2400, 0.75, 1800],
    [3, "旋转密封装置", "旋转密封装置|AH-GZ-9908/65-ZC",
     "套", 10, 5500, 55000, "", "示例厂家B", "", "", "", 5500, 0.75, 5500],
]
OLD8 = [
    ["产品名称", "规格", "类别", "单位", "数量", "采购单价", "报价比率", "备注"],
    ["耐磨弯头", "DN250", "管件", "件", 12, 1800.0, 0.85, "旧模板"],
]


def _bid_group():
    return next(g for g in ACTION_GROUPS if g[1] == "bids")


class VersionTest(unittest.TestCase):
    def test_01_version_is_357(self):
        self.assertEqual(__version__, "3.5.10")
        info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn("(3, 5, 10, 0)", info)
        self.assertIn("'3.5.10.0'", info)


class NamingTest(unittest.TestCase):
    """招投标分组改名，全局组不动"""

    def test_02_nav_first_three(self):
        self.assertEqual([a[0] for a in _bid_group()[2][:3]], LEADING)
        self.assertEqual([a[1] for a in _bid_group()[2][:3]],
                         ["_new_bid", "_import_bid_items", "_edit_selected"])

    def test_03_edit_bid_keeps_view_none(self):
        act = _bid_group()[2][2]
        self.assertEqual(act[0], "编辑招投标")
        self.assertIsNone(act[2])
        self.assertIn("全局", act[3])
        self.assertEqual(find_action("_edit_selected", "bids")[0], "编辑招投标")

    def test_04_global_entry_and_generic_fallback(self):
        groups = [g for g in ACTION_GROUPS if g[1] is None]
        self.assertEqual(len(groups), 1)
        self.assertEqual([a[0] for a in groups[0][2]],
                         ["编辑记录", "作废单据", "删除记录", "审计留痕"])
        for view in ("codes", "orders", "production", "trace", "overview"):
            with self.subTest(view=view):
                entry = find_action("_edit_selected", view)
                self.assertEqual(entry[0], "编辑记录",
                                 "其它视图不能带招投标域名标签")
                self.assertIsNone(entry[2])

    def test_05_primary_bar_order(self):
        self.assertEqual([fn for fn, _ in PRIMARY_ACTIONS["bids"][:3]],
                         ["_new_bid", "_import_bid_items", "_edit_selected"])

    def test_06_new_bid_uses_one_window_dialog(self):
        src = (ROOT / "v2/ui/panels/bid_code_actions.py").read_text(encoding="utf-8")
        seg = src[src.index("def _new_bid"):src.index("def _add_bid_item")]
        self.assertIn("dialogs.NewBidProjectDialog(self, self.db)", seg)
        self.assertNotIn("dialogs.ask(", seg)
        self.assertIn('dlg.exec() != QDialog.Accepted', seg)
        self.assertIn("self.bids.create_project(**spec[\"project\"])", seg)
        self.assertIn("self.bids.add_item(p[\"id\"], **item)", seg)
        dlg_src = (ROOT / "v2/ui/dialogs.py").read_text(encoding="utf-8")
        self.assertIn("from .bid_project_dialog import NewBidProjectDialog", dlg_src)

    def test_07_dialog_module_does_not_duplicate_column_mapping(self):
        src = (ROOT / "v2/ui/bid_project_dialog.py").read_text(encoding="utf-8")
        self.assertIn("excelio.parse_bid_item_file(path)", src)
        self.assertNotIn("TEMPLATES[", src)
        self.assertIn("def result_spec", src)


class DialogTest(unittest.TestCase):
    """一窗式对话框：项目头 + 明细表格 + 校验"""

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
        self.tmp = tempfile.mkdtemp(prefix="v357t_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.notices.clear()
        self.d = dialogs.NewBidProjectDialog(None, self.db)

    def _path(self, name):
        return str(Path(self.tmp) / name)

    def _write(self, name, matrix):
        p = self._path(name)
        excelio.export_workbook(p, {"明细": (matrix[0], matrix[1:])})
        return p

    def _set_row(self, r, vals):
        for c, text in enumerate(vals):
            self.d.table.setItem(r, c, QTableWidgetItem(str(text)))

    def test_08_window_shape(self):
        self.assertEqual(self.d.windowTitle(), "新建招投标项目")
        self.assertEqual(self.d.table.columnCount(), 9)
        self.assertEqual(HEADERS[0], "物资名称")
        self.assertEqual(HEADERS[-1], "备注（特殊要求）")
        self.assertEqual([self.d.table.horizontalHeaderItem(i).text()
                          for i in range(9)], HEADERS)
        self.assertEqual(self.d.table.rowCount(), 3)
        self.assertTrue(all(not self.d._text(r, c)
                            for r in range(3) for c in range(9)))
        self.assertEqual(self.d.edit_owner.text(), "张哥")
        self.assertEqual(self.d.edit_bid_date.text(),
                         __import__("datetime").date.today().isoformat())

    def test_09_manual_items_and_quote_column(self):
        self.d.edit_name.setText("示例电厂磨煤机备件")
        self.d.edit_customer.setText("示例客户A")
        self._set_row(0, ["导向板", "A-1", "示例厂家A", "件", 15, 660, 0.75, "", ""])
        self._set_row(1, ["锥形罩", "B-2", "示例厂家A", "套", 4, 1800, 0.75, "", ""])
        self.d._refresh_count()
        self.assertEqual(self.d._text(0, 7), "880")
        self.assertEqual(self.d._text(1, 7), "2400")
        self.assertFalse(self.d.table.item(0, 7).flags() &
                         Qt.ItemFlag.ItemIsEditable)
        spec = self.d.result_spec()
        self.assertEqual(spec["project"]["project_name"], "示例电厂磨煤机备件")
        self.assertEqual(spec["project"]["customer"], "示例客户A")
        self.assertEqual(len(spec["items"]), 2)
        self.assertEqual(set(spec["items"][0]),
                         {"product_name", "spec", "category", "unit", "qty",
                          "purchase_price", "quote_ratio", "remark"})
        self.assertEqual(spec["items"][0]["qty"], 15.0)
        self.assertEqual(spec["items"][0]["purchase_price"], 660.0)
        self.assertEqual(spec["items"][0]["quote_ratio"], 0.75)
        self.assertNotIn("quote_price", spec["items"][0])

    def test_10_validate_accepts_with_zero_items(self):
        self.d.edit_name.setText("只建项目头")
        self.d._validate()
        self.assertIsNotNone(self.d.result)
        self.assertEqual(self.d.result["items"], [])
        self.assertIsNone(self.d.result["report"])

    def test_11_validate_blocks_empty_name(self):
        self.d._validate()
        self.assertIsNone(self.d.result)
        self.assertTrue(self.notices)

    def test_12_validate_blocks_bad_rows(self):
        self.d.edit_name.setText("坏行校验")
        self._set_row(0, ["", "A", "", "件", 2, 100, 0.8, "", ""])
        self._set_row(1, ["导向板", "A", "", "件", 0, 100, 0.8, "", ""])
        self._set_row(2, ["锥形罩", "B", "", "件", 2, 100, 0, "", ""])
        self.d._validate()
        self.assertIsNone(self.d.result)
        joined = "\n".join(str(a) for a, _ in self.notices)
        for word in ("物资名称不能为空", "数量(实值)必须 > 0", "报价系数必须 > 0"):
            self.assertIn(word, joined)

    def test_13_import_real_15_column_file(self):
        p = self._write("真实表样.xlsx", MATRIX)
        self.d.edit_name.setText("一窗导入")
        self.d._load(p)
        self.assertEqual(self.d.report["header_row"], 1)
        self.assertEqual(len(self.d.report["items"]), 3)
        self.assertEqual(self.d.table.rowCount(), 3, "导入前先清掉空白待录行")
        self.assertEqual(self.d._text(0, 0), "导向板")
        self.assertIn("表头第 1 行", self.d.summary.text())
        self.assertIn("跳过列", self.d.issues.toPlainText())
        self.d._validate()
        self.assertEqual(len(self.d.result["items"]), 3)
        self.assertEqual(self.d.result["report"]["header_row"], 1)
        self.assertEqual(self.d.result["items"][0]["purchase_price"], 660.0)
        self.assertEqual(self.d.result["items"][0]["quote_ratio"], 0.75)
        self.assertEqual(self.d.result["items"][0]["category"], "示例厂家A")
        self.assertIn("技术要求", self.d.result["items"][1]["remark"])

    def test_14_import_then_manual_row_accumulates(self):
        p = self._write("真实表样.xlsx", MATRIX)
        self.d.edit_name.setText("导入后手工补录")
        self.d._load(p)
        self.d._append_row()
        r = self.d.table.rowCount() - 1
        self._set_row(r, ["手工补录", "C-3", "", "件", 6, 300, 0.6, "", ""])
        self.d._validate()
        names = [i["product_name"] for i in self.d.result["items"]]
        self.assertEqual(len(names), 4)
        self.assertEqual(names[-1], "手工补录")

    def test_15_old_8_column_template_still_works(self):
        p = self._write("旧模板.csv", OLD8)
        self.d.edit_name.setText("旧模板兼容")
        self.d._load(p)
        self.assertEqual(len(self.d.report["items"]), 1)
        self.d._validate()
        self.assertEqual(self.d.result["items"][0]["product_name"], "耐磨弯头")
        self.assertEqual(self.d.result["items"][0]["quote_ratio"], 0.85)

    def test_16_download_template_uses_single_source(self):
        out = self._path("模板.xlsx")
        with patch.object(theme, "pick_path", return_value=out), \
             patch.object(theme, "notify") as notify:
            self.d._download_template()
        notify.assert_called_once()
        rep = excelio.parse_bid_item_file(out)
        self.assertEqual(rep["header_row"], 1)
        self.assertEqual(len(rep["items"]), 3)


class EndToEndTest(unittest.TestCase):
    """主窗口 _new_bid：一次落库项目头 + 明细；独立导入入口仍在"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.apply_theme(cls.app)
        cls._notify = theme.notify
        theme.notify = lambda *a, **k: None

    @classmethod
    def tearDownClass(cls):
        theme.notify = cls._notify

    def setUp(self):
        self.db = Database(":memory:")
        self.db.init_schema()
        self.addCleanup(self.db.close)
        self.w = MainWindowV2(self.db)
        self.addCleanup(self.w.close)

    @staticmethod
    def _fake_dialog(spec, accepted=True):
        class Fake:
            def __init__(self, parent, db):
                self.result = spec

            def exec(self):
                return 1 if accepted else 0

        return Fake

    def test_17_new_bid_creates_project_and_items_in_one_go(self):
        spec = {
            "project": {"project_name": "一窗式端到端", "customer": "示例客户A",
                        "tender_no": "XJ-001", "bid_date": "2026-12-02",
                        "owner": "张哥", "remark": ""},
            "items": [
                {"product_name": "导向板", "spec": "A", "category": "示例厂家A",
                 "unit": "件", "qty": 15, "purchase_price": 660.0,
                 "quote_ratio": 0.75, "remark": ""},
                {"product_name": "锥形罩", "spec": "B", "category": "示例厂家A",
                 "unit": "套", "qty": 4, "purchase_price": 1800.0,
                 "quote_ratio": 0.75, "remark": ""},
            ],
        }
        with patch.object(dialogs, "NewBidProjectDialog",
                          self._fake_dialog(spec)):
            msg = self.w._new_bid()
        self.assertIn("投标明细 2/2 行", msg)
        heads = self.db.query("SELECT * FROM bid_projects")
        self.assertEqual(len(heads), 1)
        self.assertEqual(heads[0]["project_name"], "一窗式端到端")
        self.assertEqual(heads[0]["tender_no"], "XJ-001")
        s = BidService(self.db).summary(heads[0]["id"])
        self.assertEqual(s["count"], 2)
        self.assertEqual(s["total_purchase"], 17100.0)
        self.assertEqual(s["total_quote"], 22800.0)

    def test_18_cancel_creates_nothing(self):
        with patch.object(dialogs, "NewBidProjectDialog",
                          self._fake_dialog({}, accepted=False)):
            self.assertIsNone(self.w._new_bid())
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM bid_projects"), 0)

    def test_19_bad_single_row_does_not_destroy_project(self):
        spec = {
            "project": {"project_name": "容错", "customer": "", "tender_no": "",
                        "bid_date": "", "owner": "", "remark": ""},
            "items": [
                {"product_name": "正常行", "spec": "", "category": "",
                 "unit": "件", "qty": 1, "purchase_price": 0.0,
                 "quote_ratio": 1.0, "remark": ""},
                {"product_name": "", "spec": "", "category": "",
                 "unit": "件", "qty": 1, "purchase_price": 0.0,
                 "quote_ratio": 1.0, "remark": ""},
            ],
        }
        with patch.object(dialogs, "NewBidProjectDialog",
                          self._fake_dialog(spec)):
            msg = self.w._new_bid()
        self.assertIn("1/2 行", msg)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM bid_projects"), 1)
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM bid_items"), 1)

    def test_20_standalone_import_action_kept(self):
        self.assertTrue(callable(self.w._import_bid_items))
        self.assertEqual(find_action("_import_bid_items", "bids")[0],
                         "导入投标明细")
        self.assertTrue(hasattr(dialogs, "ImportBidItemsDialog"))

    def test_21_live_window_three_entries(self):
        from PySide6.QtWidgets import QMenu
        self.w._expand_all(True)
        g = self.w.action_tree.topLevelItem(0)
        self.assertEqual([g.child(i).text(0) for i in range(3)], LEADING)
        subs = [m for m in self.w.findChildren(QMenu)
                if m.title() == "招投标项目"]
        self.assertEqual(len(subs), 1)
        self.assertEqual([a.text() for a in subs[0].actions()[:3]], LEADING)
        self.w.switch_view("bids")
        btns = [self.w.action_bar.itemAt(i).widget().text()
                for i in range(self.w.action_bar.count())
                if self.w.action_bar.itemAt(i).widget() is not None]
        self.assertEqual(btns[:3], LEADING)


if __name__ == "__main__":
    unittest.main(verbosity=2)
