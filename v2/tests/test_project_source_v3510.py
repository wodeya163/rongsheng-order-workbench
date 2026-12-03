#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v3.5.10 回归：招投标 / 询配码项目「项目来源」（2026-12-03）

验收口径（张哥原话）：
  「招投标项目模块新增招标项目填写字段增加项目来源，可直接输入，也可从下拉列表选取，
    询配码项目模块的新增询配码项目填写字段也是如此」

锁定内容：
  1 两个新建窗口项目头 6 → 7 字段，新增「项目来源」；
    可编辑下拉（预设四值 + 历史候选自动累积 + 关键字包含匹配）+ 自由手输
  2 bid_projects / code_projects 各一列 project_source；
    老库靠 SCHEMA_ADDITIONS 幂等补列，schema_meta 仍 v7、零迁移、历史留空
  3 服务层两个 create_project 落库；编辑记录 / 编辑招投标可改；
    主结果表新增「项目来源」列并纳入关键字检索；导出 SELECT * 自动带出
  4 core/project_sources.py 是候选口径单一来源，预设与订单来源同源；
    build_v2.py / spec 两个隐藏导入齐全

运行：python -m pytest v2/tests/test_project_source_v3510.py -q
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication                     # noqa: E402

from v2 import __version__                                    # noqa: E402
from v2.app_v2 import ensure_font                             # noqa: E402
from v2.core import order_fields as ofdefs                    # noqa: E402
from v2.core import project_sources as ps                     # noqa: E402
from v2.core.db import CURRENT_SCHEMA_VERSION, Database, SCHEMA_ADDITIONS  # noqa: E402
from v2.domains import BidService, PartCodeService            # noqa: E402
from v2.domains.maintenance import MaintenanceService, ENTITY_SPECS  # noqa: E402
from v2.ui import dialogs, theme                              # noqa: E402
from v2.ui.main_window_v2 import MainWindowV2                 # noqa: E402
from v2.ui.projectsourcefield import ProjectSourceComboBox   # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TABLES = ("bid_projects", "code_projects")


class VersionTest(unittest.TestCase):
    def test_01_version_four_places(self):
        self.assertEqual(__version__, "3.5.10")
        info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn("(3, 5, 10, 0)", info)
        self.assertIn("'3.5.10.0'", info)


class SchemaTest(unittest.TestCase):
    """① 幂等补列：新库有列，老库升级补列，零迁移、历史数据留空"""

    def test_02_ddl_and_additions(self):
        ddl = (ROOT / "v2/core/schema.sql").read_text(encoding="utf-8")
        self.assertEqual(ddl.count("project_source TEXT"), 2)
        self.assertIn('"bid_projects": [("project_source", "TEXT")]',
                      (ROOT / "v2/core/db.py").read_text(encoding="utf-8"))
        for table in TABLES:
            with self.subTest(table=table):
                self.assertIn(("project_source", "TEXT"),
                              SCHEMA_ADDITIONS[table])

    def test_03_schema_meta_still_v7(self):
        # 补列由 _ensure_columns() 完成，不写 schema_meta 新版本记录
        self.assertEqual(CURRENT_SCHEMA_VERSION, 7)
        db = Database(":memory:")
        self.addCleanup(db.close)
        db.init_schema()
        self.assertEqual(db.schema_version(), 7)

    def test_04_new_db_has_column_and_default_empty(self):
        db = Database(":memory:")
        self.addCleanup(db.close)
        db.init_schema()
        for table in TABLES:
            with self.subTest(table=table):
                cols = {r["name"] for r in db.query(f"PRAGMA table_info({table})")}
                self.assertIn("project_source", cols)
        p = BidService(db).create_project("无来源项目")
        c = PartCodeService(db).create_project("无来源配码")
        self.assertEqual(p["project_source"], "")
        self.assertEqual(c["project_source"], "")

    def test_05_legacy_db_repairs_column_keeps_data(self):
        db = Database(":memory:")
        self.addCleanup(db.close)
        db.init_schema()
        BidService(db).create_project("历史招标", project_source="北电电力")
        PartCodeService(db).create_project("历史配码", project_source="厦门龙净")
        for table in TABLES:
            db.execute(f"ALTER TABLE {table} DROP COLUMN project_source")
        before = db.schema_version()
        db.init_schema()
        for table in TABLES:
            with self.subTest(table=table):
                cols = {r["name"] for r in db.query(f"PRAGMA table_info({table})")}
                self.assertIn("project_source", cols)
        self.assertEqual(db.schema_version(), before)
        self.assertEqual(db.scalar(f"SELECT COUNT(*) FROM bid_projects"), 1)
        self.assertEqual(db.scalar(f"SELECT COUNT(*) FROM code_projects"), 1)
        # 历史项目不猜不回填，一律留空（db.scalar 的 default=0 会把 NULL 转成 0，
        # 所以直接取原始行判断）
        row = db.query_one("SELECT project_source FROM bid_projects LIMIT 1")
        self.assertIn(row["project_source"], (None, ""))


class CoreSourceTest(unittest.TestCase):
    """② 候选口径单一来源：预设 + 历史去重 + 占位清洗"""

    def test_06_presets_share_order_source(self):
        self.assertEqual(ps.PROJECT_SOURCES, tuple(ofdefs.ORDER_SOURCES))
        self.assertEqual(len(ps.PROJECT_SOURCES), 4)

    def test_07_clean_and_source_value(self):
        self.assertEqual(ps.clean_sources([" 甲 ", "甲", "", "—", "无", "乙"]),
                         ["甲", "乙"])
        self.assertEqual(ps.source_value("  "), "")
        self.assertEqual(ps.source_value("（未填）"), "")
        self.assertEqual(ps.source_value("  国能e购  "), "国能e购")

    def test_08_collect_and_merge(self):
        db = Database(":memory:")
        self.addCleanup(db.close)
        db.init_schema()
        BidService(db).create_project("A", project_source="国能e购")
        BidService(db).create_project("B", project_source="国能e购")
        PartCodeService(db).create_project("C", project_source="老客户转介")
        self.assertEqual(ps.collect_project_sources(db),
                         ["国能e购", "老客户转介"])
        names = ps.all_project_sources(db)
        self.assertEqual(names[:4], list(ps.PROJECT_SOURCES))
        self.assertEqual(names[4:], ["国能e购", "老客户转介"])
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(ps.all_project_sources(None)), 4)

    def test_09_source_options_keeps_current_value(self):
        opts = ps.source_options(None, current="国能e购")
        self.assertEqual(opts[0], ("（未填）", ""))
        self.assertIn(("国能e购", "国能e购"), opts)
        self.assertEqual(ps.source_options(None, current="")[0][1], "")

    def test_10_collect_survives_missing_table(self):
        self.assertEqual(ps.collect_project_sources(None), [])
        db = Database(":memory:")
        self.addCleanup(db.close)
        db.init_schema()
        PartCodeService(db).create_project("配码", project_source="老客户转介")
        db.execute("DROP TABLE bid_projects")
        # 一张表被删，另一张仍可正常收集，绝不抛异常
        self.assertEqual(ps.collect_project_sources(db), ["老客户转介"])


class DialogTest(unittest.TestCase):
    """③ 两个新建窗口：控件可编辑、可下拉、可手输、result_spec 带字段"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        ensure_font(cls.app)
        theme.apply_theme(cls.app)

    def setUp(self):
        self.db = Database(":memory:")
        self.db.init_schema()
        self.addCleanup(self.db.close)

    def _assert_widget(self, dlg):
        self.assertIsInstance(dlg.edit_source, ProjectSourceComboBox)
        self.assertTrue(dlg.edit_source.isEditable())
        self.assertEqual(dlg.edit_source.names()[:4], list(ps.PROJECT_SOURCES))
        self.assertGreaterEqual(len(dlg.edit_source.names()), 4)

    def test_11_bid_dialog_widget_and_manual_input(self):
        d = dialogs.NewBidProjectDialog(None, self.db)
        self.addCleanup(d.close)
        self._assert_widget(d)
        self.assertEqual(d.edit_source.source_value(), "")
        d.edit_name.setText("招标甲")
        d.edit_source.setText("  国能e购  ")
        spec = d.result_spec()
        self.assertEqual(spec["project"]["project_source"], "国能e购")
        d._validate()
        self.assertEqual(d.result["project"]["project_source"], "国能e购")

    def test_12_code_dialog_widget_and_dropdown_pick(self):
        d = dialogs.NewCodeProjectDialog(None, self.db)
        self.addCleanup(d.close)
        self._assert_widget(d)
        d.edit_name.setText("配码甲")
        d.edit_source.setCurrentIndex(1)          # 预设「北电电力」
        self.assertEqual(d.edit_source.source_value(), "北电电力")
        self.assertEqual(d.result_spec()["project"]["project_source"], "北电电力")

    def test_13_manual_value_accumulates_into_dropdown(self):
        d = dialogs.NewBidProjectDialog(None, self.db)
        d.edit_name.setText("手输来源")
        d.edit_source.setText("国能e购平台")
        d._validate()
        BidService(self.db).create_project(**d.result["project"])
        d.close()
        fresh = dialogs.NewCodeProjectDialog(None, self.db)
        self.addCleanup(fresh.close)
        self.assertIn("国能e购平台", fresh.edit_source.names())
        self.assertEqual(fresh.edit_source.matching("国能"), ["国能e购平台"])

    def test_14_head_has_seven_fields_and_legacy_forms_follow(self):
        for name in ("v2/ui/bid_project_dialog.py", "v2/ui/code_project_dialog.py"):
            with self.subTest(file=name):
                src = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("项目头 · 7 字段", src)
                self.assertIn("(\"项目来源\", self.edit_source)", src)
                self.assertIn('"project_source": self.edit_source.source_value()', src)
        for maker in (dialogs.bid_project_fields, dialogs.code_project_fields):
            with self.subTest(maker=maker.__name__):
                f = next(x for x in maker() if x["key"] == "project_source")
                self.assertEqual(f["type"], "combo")
                self.assertTrue(f["editable"])


class EditAndViewTest(unittest.TestCase):
    """④ 编辑记录可改、主界面可见、检索可用、端到端落库"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        ensure_font(cls.app)
        theme.apply_theme(cls.app)

    def setUp(self):
        self.db = Database(":memory:")
        self.db.init_schema()
        self.addCleanup(self.db.close)

    def test_15_maintenance_spec_and_field_defs(self):
        m = MaintenanceService(self.db)
        bid = BidService(self.db).create_project("招标乙", project_source="国能e购")
        code = PartCodeService(self.db).create_project("配码乙")
        for entity in ("bid_project", "code_project"):
            with self.subTest(entity=entity):
                f = next(x for x in ENTITY_SPECS[entity]["fields"]
                         if x["key"] == "project_source")
                self.assertEqual(f["type"], "combo")
                self.assertTrue(f["editable"])
        fd = next(x for x in m.field_defs("bid_project", bid["id"])
                  if x["key"] == "project_source")
        self.assertEqual(fd["default"], "国能e购")
        self.assertIn(("国能e购", "国能e购"), fd["options"])
        changed = m.edit("bid_project", bid["id"],
                         {"project_source": "京东平台"}, operator="张哥")
        self.assertEqual(changed["project_source"], "京东平台")
        code_fd = next(x for x in m.field_defs("code_project", code["id"])
                       if x["key"] == "project_source")
        self.assertEqual(code_fd["default"], "")

    def test_16_main_tables_show_column_and_search_field(self):
        BidService(self.db).create_project("招标丙", project_source="厦门龙净")
        PartCodeService(self.db).create_project("配码丙", project_source="北电电力")
        w = MainWindowV2(self.db)
        self.addCleanup(w.close)
        for view, table in (("bids", "tbl_bids"), ("codes", "tbl_codes")):
            with self.subTest(view=view):
                w.switch_view(view)
                w.refresh_all()
                heads = [getattr(w, table).horizontalHeaderItem(i).text()
                         for i in range(getattr(w, table).columnCount())]
                self.assertIn("项目来源", heads)
        src = (ROOT / "v2/ui/panels/views.py").read_text(encoding="utf-8")
        self.assertIn('"bp.project_source"', src)
        self.assertIn('"cp.project_source"', src)

    def test_17_end_to_end_new_bid_and_new_code(self):
        def fake(spec):
            class Fake:
                def __init__(self, parent, db):
                    self.result = spec

                def exec(self):
                    return 1                       # QDialog.Accepted

                def result_spec(self):
                    return spec
            return Fake

        w = MainWindowV2(self.db)
        self.addCleanup(w.close)
        bid_spec = {"project": {"project_name": "端到端招标", "customer": "中山粤海",
                                "project_source": "国能e购", "tender_no": "",
                                "bid_date": "", "owner": "", "remark": ""},
                    "items": [], "source": "dialog", "report": None}
        code_spec = {"project": {"project_name": "端到端配码", "customer": "",
                                 "project_source": "京东平台", "file_path": "",
                                 "version": "V1", "owner": "", "remark": ""},
                     "items": [], "source": "dialog", "report": None}
        with patch.object(dialogs, "NewBidProjectDialog", fake(bid_spec)):
            w._new_bid()
        with patch.object(dialogs, "NewCodeProjectDialog", fake(code_spec)):
            w._new_code()
        self.assertEqual(self.db.scalar(
            "SELECT project_source FROM bid_projects WHERE project_name='端到端招标'"),
            "国能e购")
        self.assertEqual(self.db.scalar(
            "SELECT project_source FROM code_projects WHERE project_name='端到端配码'"),
            "京东平台")


class WiringTest(unittest.TestCase):
    """⑤ 打包接线与单一来源断言"""

    def test_18_build_hidden_imports(self):
        src = (ROOT / "build_v2.py").read_text(encoding="utf-8")
        self.assertIn('"v2.core.project_sources"', src)
        self.assertIn('"v2.ui.projectsourcefield"', src)
        spec = (ROOT / "订单管理工作台.spec").read_text(encoding="utf-8")
        self.assertIn("'v2.ui.projectsourcefield'", spec)

    def test_19_service_layer_writes_column(self):
        for name in ("v2/domains/bid.py", "v2/domains/partcode.py"):
            with self.subTest(file=name):
                src = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("project_source: str = \"\"", src)
                self.assertIn('"project_source": project_source', src)

    def test_20_no_second_preset_list(self):
        src = (ROOT / "v2/core/project_sources.py").read_text(encoding="utf-8")
        self.assertIn("PROJECT_SOURCES = tuple(ofdefs.ORDER_SOURCES)", src)
        self.assertNotIn("北电电力", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
