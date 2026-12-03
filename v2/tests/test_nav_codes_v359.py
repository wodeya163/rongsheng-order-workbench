#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v3.5.9 回归：询配码项目分组的补录入口顺序（2026-12-03）

验收口径（张哥原话，P1 备选项）：
  「将导入配码明细 / 录入询配码明细也像招投标那样紧跟在新增询配码项目后面」

锁定内容：
  1 ACTION_GROUPS["codes"] 前三项：
    新增询配码项目 → 导入配码明细 → 录入询配码明细
  2 其余动作相对顺序保持，7 项无重复、无丢失；
    招投标组、订单组、单据维护组顺序不受影响
  3 PRIMARY_ACTIONS["codes"] 前三项与导航同序且不重复
  4 业务子菜单改为吃 ACTION_GROUPS[1]（单一数据源），
    主窗口仍守住 <900 行架构护栏
  5 实建窗口：导航树 / 业务子菜单 / 快捷栏 / 更多操作四处同序
  6 codes 视图下 find_action("_edit_selected") 仍回落全局「编辑记录」

运行：python -m pytest v2/tests/test_nav_codes_v359.py -q
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from v2 import __version__                                    # noqa: E402
from v2.ui.main_window_v2 import (ACTION_GROUPS, MainWindowV2)  # noqa: E402
from v2.ui.panels.common import PRIMARY_ACTIONS, find_action  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LEADING = ["新增询配码项目", "导入配码明细", "录入询配码明细"]
LEADING_FNS = ["_new_code", "_import_code_items", "_add_code_item"]
TAIL = ["提交配码文件", "查看订单批次", "下载导入模板", "导出配码数据"]


def _group(key):
    return next(g for g in ACTION_GROUPS if g[1] == key)


def _code_acts():
    return _group("codes")[2]


class VersionTest(unittest.TestCase):
    """版本号四处一致：源码 / version_info / 发布清单 / 冻结包"""

    def test_01_version(self):
        self.assertEqual(__version__, "3.5.10")
        info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn("(3, 5, 10, 0)", info)
        self.assertIn("'3.5.10.0'", info)


class DataSourceTest(unittest.TestCase):
    """① 单一数据源：导航顺序、方法名、tooltip 与去重"""

    def test_02_group_title_and_leading(self):
        self.assertEqual(_group("codes")[0], "询配码项目")
        self.assertEqual([a[0] for a in _code_acts()[:3]], LEADING)
        self.assertEqual([a[1] for a in _code_acts()[:3]], LEADING_FNS)

    def test_03_tail_relative_order_kept(self):
        self.assertEqual([a[0] for a in _code_acts()], LEADING + TAIL)
        self.assertEqual(len(_code_acts()), 7)

    def test_04_import_appears_exactly_once(self):
        labels = [a[0] for a in _code_acts()]
        self.assertEqual(labels.count("导入配码明细"), 1)
        self.assertEqual(labels.count("录入询配码明细"), 1)
        self.assertEqual(labels.index("导入配码明细"), 1)
        self.assertEqual(labels.index("录入询配码明细"), 2)

    def test_05_naming_rules_still_hold(self):
        for act in _code_acts():
            with self.subTest(action=act[0]):
                self.assertEqual(len(act), 4)
                self.assertLessEqual(len(act[0]), 8)
                self.assertGreaterEqual(len(act[3]), 8)
                self.assertEqual(act[2], "codes")

    def test_06_other_groups_untouched(self):
        self.assertEqual([a[0] for a in _group("bids")[2][:3]],
                         ["新增招标项目", "导入投标明细", "编辑招投标"])
        self.assertEqual([a[0] for a in _group("orders")[2][:3]],
                         ["新增订单", "录入订单明细", "导入订单明细"])
        self.assertEqual([a[0] for a in _group(None)[2]],
                         ["编辑记录", "作废单据", "删除记录", "审计留痕"])

    def test_07_primary_bar_same_order_and_no_duplicates(self):
        fns = [fn for fn, _ in PRIMARY_ACTIONS["codes"]]
        self.assertEqual(fns[:3], LEADING_FNS)
        self.assertEqual(len(fns), len(set(fns)), "快捷栏不得重复摆同一入口")
        for fn in fns:
            with self.subTest(fn=fn):
                self.assertTrue(callable(getattr(MainWindowV2, fn, None)))


class SingleSourceTest(unittest.TestCase):
    """② 主窗口业务子菜单不再手写一份询配码清单"""

    def test_08_business_menu_uses_action_groups(self):
        src = (ROOT / "v2/ui/main_window_v2.py").read_text(encoding="utf-8")
        self.assertIn("ctitle, _ckey, code_acts = ACTION_GROUPS[1]", src)
        self.assertIn("sub_code = m_biz.addMenu(ctitle)", src)
        self.assertIn("for label, fn_name, view, tip in code_acts:", src)
        self.assertNotIn('for text, fn in [("新增询配码项目", self._new_code)', src)
        self.assertLess(len(src.splitlines()), 900,
                        "主窗口必须守住 <900 行的架构护栏")

    def test_09_global_edit_still_falls_back(self):
        entry = find_action("_edit_selected", "codes")
        self.assertEqual(entry[0], "编辑记录")
        self.assertIsNone(entry[2])
        self.assertEqual(find_action("_import_code_items", "codes")[0],
                         "导入配码明细")


class LiveWindowTest(unittest.TestCase):
    """③ 实建窗口：树 / 菜单 / 快捷栏 / 更多操作真的按新顺序渲染"""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        from v2.app_v2 import ensure_font
        from v2.ui import theme
        from v2.core.db import Database
        cls.app = QApplication.instance() or QApplication([])
        ensure_font(cls.app)
        theme.apply_theme(cls.app)
        cls.db = Database(":memory:")
        cls.w = MainWindowV2(cls.db)
        cls.w._expand_all(True)

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        cls.db.close()

    def _buttons(self):
        bar = self.w.action_bar
        return [bar.itemAt(i).widget().text()
                for i in range(bar.count())
                if bar.itemAt(i).widget() is not None]

    def _more_labels(self):
        from PySide6.QtWidgets import QPushButton
        more = next(b for b in self.w.action_bar_host.findChildren(QPushButton)
                    if b.objectName() == "MoreActions")
        return [a.text() for a in more.menu().actions()]

    def test_10_tree_group_and_first_children(self):
        g = self.w.action_tree.topLevelItem(1)
        self.assertIn("询配码项目", g.text(0))
        self.assertEqual([g.child(i).text(0) for i in range(3)], LEADING)

    def test_11_business_submenu_full_order(self):
        from PySide6.QtWidgets import QMenu
        # 走 QMainWindow 的 QMenu 子对象树，别用 QAction.menu() 的临时包装
        subs = [m for m in self.w.findChildren(QMenu)
                if m.title() == "询配码项目"]
        self.assertEqual(len(subs), 1)
        self.assertEqual([a.text() for a in subs[0].actions()],
                         [a[0] for a in _code_acts()],
                         "业务子菜单必须与导航数据源逐项同序")

    def test_12_action_bar_buttons(self):
        self.w.switch_view("codes")
        self.assertEqual(self._buttons()[:3], LEADING)

    def test_13_more_menu_leading_actions(self):
        self.w.switch_view("codes")
        self.assertEqual(self._more_labels()[:3], LEADING)


if __name__ == "__main__":
    unittest.main(verbosity=2)
