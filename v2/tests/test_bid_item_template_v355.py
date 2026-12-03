#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v3.5.5 回归：投标明细导入模板对齐 15 列真实表样（2026-12-02）

锁定六条硬口径：
  1. 模板严格 15 列、顺序与源表一致，G1 / L1 两个「合计」都保留；
  2. 解析走【列序号】，重复列名不冲突；J1 表头含换行也能识别；
  3. 序号 / 合计 / 含税报价 / 对外报价 / 空占位列一律不入库；
  4. 采购预算 = purchase_price、报价系数 = quote_ratio，
     对外报价由程序按 purchase_price ÷ quote_ratio 重算；
  5. 表头可在前 12 行任意位置，公式列 / 图片锚点撑大的空行不产生假明细；
  6. 旧 8 列模板与 map_template_rows() 旧签名保持可用。
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from v2 import __version__
from v2.core import excelio
from v2.core import bid_fields as bf
from v2.core.db import Database
from v2.domains import BidService
from v2.ui import dialogs, theme

REAL_MATRIX = [
    ["序号", "物资名称", "规格型号", "单位", "数量", "含税单价", "合计",
     "技术要求", "品牌/厂家", "备注\n（特殊要求）", "含税报价", "合计",
     "对外报价", "报价系数", "采购预算"],
    [1, "导向板二", "导向板二|200MG31.11.12.07.93；材质：Cr2021，配15片金属垫片。",
     "件", 15, 880, 13200, "", "示例厂家A", "", "", "", 880, 0.75, 660],
    [2, "锥形罩", "锥形罩|磨煤机型号：ZGM95K-Ⅱ，图号：MG31.11.08，盖板材质NM400。",
     "套", 4, 2400, 9600, "硬度 HRC≥58", "示例厂家A", "25 天内供货",
     "", "", 2400, 0.75, 1800],
    [3, "旋转密封装置", "旋转密封装置|型号：AH-GZ-9908/65-ZC，含安装技术指导。",
     "套", 10, 5500, 55000, "", "示例厂家B", "", "", "", 5500, 0.75, 5500],
]


class BidTemplateV355Test(unittest.TestCase):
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
        self.svc = BidService(self.db)
        self.tmp = tempfile.mkdtemp(prefix="v355t_")
        self.addCleanup(self.db.close)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _path(self, name):
        return str(Path(self.tmp) / name)

    def _write(self, name, matrix):
        p = self._path(name)
        excelio.export_workbook(p, {"明细": (matrix[0], matrix[1:])})
        return p

    # ── 1. 模板定义 ────────────────────────────────────────
    def test_01_version_is_355(self):
        self.assertEqual(__version__, "3.5.10")

    def test_02_headers_are_15_and_keep_duplicate_total(self):
        h = bf.headers()
        self.assertEqual(len(h), 15)
        self.assertEqual(h[0], "序号")
        self.assertEqual(h[1], "物资名称")
        self.assertEqual(h[6], "合计")
        self.assertEqual(h[9], "备注（特殊要求）")
        self.assertEqual(h[11], "合计", "第二个「合计」必须保留，源表就是这样")
        self.assertEqual(h[14], "采购预算")

    def test_03_template_registered_and_uses_single_source(self):
        tpl = excelio.TEMPLATES["bid_item"]
        self.assertEqual(tpl["headers"], bf.headers())
        self.assertEqual(tpl["fields"], bf.DB_KEYS)
        self.assertEqual(len(tpl["samples"]), 3)

    def test_04_norm_equates_newline_header(self):
        self.assertEqual(bf._norm("备注\n（特殊要求）"), bf._norm("备注（特殊要求）"))
        self.assertEqual(bf._norm("品牌/厂家"), bf._norm("品牌／厂家"))
        self.assertEqual(bf._norm(" 合计 "), bf._norm("合计"))

    # ── 2. 列定位：重名列 / 含换行表头 / 表头不在首行 ─────────
    def test_05_resolve_columns_skips_both_total_columns(self):
        res = bf.resolve_columns(REAL_MATRIX[0])
        self.assertEqual(res["colmap"]["product_name"], 1)
        self.assertEqual(res["colmap"]["spec"], 2)
        self.assertEqual(res["colmap"]["qty"], 4)
        self.assertEqual(res["colmap"]["quote_ratio"], 13)
        self.assertEqual(res["colmap"]["purchase_price"], 14)
        self.assertEqual(len(res["skipped"]), 5)
        self.assertEqual(sum(1 for s in res["skipped"] if s.startswith("合计")), 2)
        self.assertIn("备注\n（特殊要求）", res["matched"])
        self.assertEqual(res["ignored"], [])

    def test_06_locate_header_first_row(self):
        loc = bf.locate_header(REAL_MATRIX)
        self.assertEqual(loc["header_index"], 0)
        self.assertTrue(loc["header_found"])

    def test_07_locate_header_with_preamble(self):
        matrix = [["磨煤机备件采购清单"], ["编制日期：2026-12-02"], [] ,
                  REAL_MATRIX[0]] + REAL_MATRIX[1:]
        rep = bf.parse_matrix(matrix)
        self.assertEqual(rep["header_row"], 4)
        self.assertEqual(rep["skipped_preamble_rows"], 3)
        self.assertEqual(len(rep["items"]), 3)
        self.assertEqual(rep["item_rows"], [5, 6, 7])
        self.assertTrue(any(i["level"] == "info" and "表头位于第 4 行" in i["reason"]
                            for i in rep["issues"]))

    # ── 3. 真实表解析 ──────────────────────────────────────
    def test_08_real_layout_produces_three_items(self):
        rep = bf.parse_matrix(REAL_MATRIX)
        self.assertEqual(len(rep["items"]), 3)
        self.assertEqual(rep["header_found"], True)
        a = rep["items"][0]
        self.assertEqual(a["product_name"], "导向板二")
        self.assertEqual(a["unit"], "件")
        self.assertEqual(a["qty"], 15.0)
        self.assertEqual(a["purchase_price"], 660.0)
        self.assertEqual(a["quote_ratio"], 0.75)
        self.assertEqual(a["category"], "示例厂家A")
        self.assertEqual(a["remark"], "")

    def test_09_long_spec_is_kept_verbatim(self):
        a = bf.parse_matrix(REAL_MATRIX)["items"][0]
        self.assertEqual(a["spec"], REAL_MATRIX[1][2])
        self.assertIn("|", a["spec"])
        self.assertGreater(len(a["spec"]), 40)

    def test_10_tech_and_note_merge_into_remark(self):
        b = bf.parse_matrix(REAL_MATRIX)["items"][1]
        self.assertIn("技术要求：硬度 HRC≥58", b["remark"])
        self.assertIn("备注：25 天内供货", b["remark"])

    def test_11_quote_price_is_recomputed_not_imported(self):
        for it in bf.parse_matrix(REAL_MATRIX)["items"]:
            self.assertAlmostEqual(self.svc.quote_price(it),
                                   it["purchase_price"] / it["quote_ratio"], places=2)
        self.assertAlmostEqual(self.svc.quote_price(bf.parse_matrix(REAL_MATRIX)["items"][0]),
                               880.0, places=2)

    def test_12_inconsistent_quote_unit_only_warns(self):
        rep = bf.parse_matrix(REAL_MATRIX)
        warns = [i for i in rep["issues"] if i["level"] == "warn"]
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0]["row"], 4)
        self.assertIn("不一致", warns[0]["reason"])
        self.assertFalse(warns[0]["fatal"])
        self.assertEqual(len(rep["items"]), 3, "只提示，不能丢整行")

    def test_13_items_only_contain_add_item_kwargs(self):
        allowed = {"product_name", "spec", "category", "unit", "qty",
                   "purchase_price", "quote_ratio", "remark"}
        for it in bf.parse_matrix(REAL_MATRIX)["items"]:
            self.assertEqual(set(it), allowed)

    def test_14_parsed_items_really_write_to_db(self):
        bp = self.svc.create_project("15列导入测试")
        for it in bf.parse_matrix(REAL_MATRIX)["items"]:
            self.svc.add_item(bp["id"], **it)
        rows = self.svc.list_items(bp["id"])
        self.assertEqual(len(rows), 3)
        self.assertEqual([r["line_no"] for r in rows], [1, 2, 3], "序号列不入库，由程序生成")
        self.assertAlmostEqual(rows[0]["quote_price"], 880.0, places=2)
        self.assertEqual(self.svc.summary(bp["id"])["count"], 3)

    # ── 4. 坏行 / 空行 / 汇总行 ─────────────────────────────
    def test_15_bad_rows_are_diagnosed_not_silent(self):
        bad = [REAL_MATRIX[0],
               [1, "", "有规格没名称", "件", 5, 100, 500, "", "", "", "", "", 100, 0.8, 80],
               [2, "数量为零的物资", "X", "件", 0, 100, 0, "", "", "", "", "", 100, 0.8, 80],
               [3, "合计", "", "", "", "", "", "", "", "", "", "", "", "", ""]]
        rep = bf.parse_matrix(bad)
        self.assertEqual(rep["items"], [])
        fatal = [i for i in rep["issues"] if i["fatal"]]
        warns = [i for i in rep["issues"] if i["level"] == "warn"]
        self.assertEqual(len(fatal), 2)
        self.assertEqual([i["row"] for i in fatal], [2, 3])
        self.assertTrue(any("汇总" in i["reason"] for i in warns))

    def test_16_blank_rows_and_image_anchor_rows_produce_nothing(self):
        matrix = REAL_MATRIX + [[None] * 15] * 8
        rep = bf.parse_matrix(matrix)
        self.assertEqual(len(rep["items"]), 3)
        self.assertEqual(rep["item_rows"], [2, 3, 4])

    def test_17_missing_required_columns_is_a_clear_error(self):
        rep = bf.parse_matrix([["编码", "金额"], ["A1", 100]])
        self.assertEqual(rep["items"], [])
        self.assertTrue(rep["issues"][0]["fatal"])
        self.assertIn("物资名称", rep["issues"][0]["reason"])
        self.assertIn("下载导入模板", rep["issues"][0]["reason"])

    def test_18_no_budget_falls_back_to_quote_unit_price(self):
        matrix = [["物资名称", "单位", "数量", "含税单价"],
                  ["简化表物资", "件", 3, 450.0]]
        rep = bf.parse_matrix(matrix)
        self.assertEqual(len(rep["items"]), 1)
        it = rep["items"][0]
        self.assertEqual(it["purchase_price"], 450.0)
        self.assertEqual(it["quote_ratio"], 1.0)
        self.assertTrue(any("含税单价" in i["reason"] for i in rep["issues"]))

    def test_19_non_positive_ratio_falls_back_to_one(self):
        row = list(REAL_MATRIX[1])
        row[13] = 0
        rep = bf.parse_matrix([REAL_MATRIX[0], row])
        self.assertEqual(rep["items"][0]["quote_ratio"], 1.0)
        self.assertTrue(any("报价系数" in i["reason"] for i in rep["issues"]))

    # ── 5. 文件通道 / 模板往返 / 向后兼容 ────────────────────
    def test_20_xlsx_template_roundtrip_with_formulas(self):
        p = self._path("tpl.xlsx")
        excelio.export_template(p, "bid_item")
        from openpyxl import load_workbook
        wb = load_workbook(p)
        ws = wb.worksheets[0]
        self.assertEqual(ws.max_column, 15)
        self.assertEqual(ws["G2"].value, "=F2*E2")
        self.assertEqual(ws["M2"].value, "=O2/N2")
        wb.close()
        rep = excelio.parse_bid_item_file(p)
        self.assertEqual(rep["header_row"], 1)
        self.assertTrue(rep["header_found"])
        self.assertEqual(len(rep["items"]), 3)
        self.assertEqual([i["level"] for i in rep["issues"]], [],
                         "模板自己的示例必须自洽，不能一打开就报警")

    def test_21_csv_template_roundtrip(self):
        p = self._path("tpl.csv")
        excelio.export_template(p, "bid_item")
        rep = excelio.parse_bid_item_file(p)
        self.assertEqual(len(rep["items"]), 3)
        self.assertEqual(rep["items"][0]["purchase_price"], 660.0)

    def test_22_real_layout_xlsx_file_roundtrip(self):
        p = self._write("real15.xlsx", REAL_MATRIX)
        rep = excelio.parse_bid_item_file(p)
        self.assertEqual(len(rep["items"]), 3)
        self.assertEqual(rep["items"][2]["product_name"], "旋转密封装置")
        self.assertEqual(rep["path"], p)

    def test_23_legacy_8_column_template_still_works(self):
        matrix = [["产品名称", "规格", "类别", "单位", "数量", "采购单价",
                   "报价比率", "备注"],
                  ["耐磨弯头", "DN250", "管件", "件", 12, 1800.0, 0.85, "旧模板"]]
        rep = bf.parse_matrix(matrix)
        self.assertEqual(len(rep["items"]), 1)
        it = rep["items"][0]
        self.assertEqual(it["product_name"], "耐磨弯头")
        self.assertEqual(it["qty"], 12.0)
        self.assertEqual(it["purchase_price"], 1800.0)
        self.assertEqual(it["quote_ratio"], 0.85)
        self.assertEqual(it["remark"], "旧模板")

    def test_24_legacy_map_template_rows_signature(self):
        p = self._path("tpl.csv")
        excelio.export_template(p, "bid_item")
        mapped = excelio.map_template_rows("bid_item", excelio.import_rows(p))
        self.assertEqual(len(mapped), 3)
        self.assertEqual(mapped[0]["product_name"], "导向板")
        self.assertEqual(mapped[0]["purchase_price"], 660.0)

    # ── 6. UI 向导 ─────────────────────────────────────────
    def test_25_import_dialog_loads_real_layout(self):
        self.svc.create_project("UI 导入测试")
        dlg = dialogs.ImportBidItemsDialog(None, self.db)
        self.addCleanup(dlg.close)
        p = self._write("ui15.xlsx", REAL_MATRIX)
        dlg._load(p)
        self.assertEqual(len(dlg.report["items"]), 3)
        self.assertEqual(dlg.table.columnCount(), 9)
        self.assertEqual(dlg.table.rowCount(), 3)
        self.assertIn("表头第 1 行", dlg.summary.text())
        self.assertTrue(dlg._ok_btn.isEnabled())
        self.assertIn("导入 3 行", dlg._ok_btn.text())

    def test_26_import_dialog_shows_diagnosis_on_bad_header(self):
        self.svc.create_project("UI 诊断测试")
        dlg = dialogs.ImportBidItemsDialog(None, self.db)
        self.addCleanup(dlg.close)
        p = self._write("bad.xlsx", [["编码", "金额"], ["A1", 100]])
        dlg._load(p)
        self.assertEqual(len(dlg.report["items"]), 0)
        self.assertIn("没找到必需列", dlg.issues.toPlainText())
        self.assertFalse(dlg._ok_btn.isEnabled())

    def test_27_import_items_routes_to_new_dialog(self):
        seen = {}

        class Fake:
            def __init__(self, parent, db):
                seen["kind"] = "bid"
                self.result = {"count": 7}

            def exec(self):
                return dialogs.QDialog.Accepted

        original = dialogs.ImportBidItemsDialog
        dialogs.ImportBidItemsDialog = Fake
        try:
            self.assertEqual(dialogs.import_items(None, self.db, "bid_item"), 7)
            self.assertEqual(seen["kind"], "bid")
        finally:
            dialogs.ImportBidItemsDialog = original

    def test_28_unknown_import_kind_raises(self):
        with self.assertRaises(ValueError):
            dialogs.import_items(None, self.db, "no_such_kind")


if __name__ == "__main__":
    unittest.main()
