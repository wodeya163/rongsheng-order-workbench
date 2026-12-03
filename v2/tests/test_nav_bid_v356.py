#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v3.5.6 回归：操作导航命名与操作顺序（2026-12-02）

验收口径（张哥原话）：
  「将操作导航中的询报价与招投标更改为招投标项目，其它位置同名称也做修改，
    将导入投标明细操作按钮放在新建招投标后，将编辑记录放在导入投标明细后」

锁定内容：
  1 分组标题 / 业务子菜单 / 视图徽标 / 查询菜单 / 查询面板 / 窗口标题
    与品牌副标题统一「招投标项目」，源码里不再残留旧显示名
  2 ACTION_GROUPS["bids"] 与 PRIMARY_ACTIONS["bids"] 前三项同序：
    新增招标项目 → 导入投标明细 → 编辑招投标
  3 招投标分组里的「编辑招投标」view=None（不切视图、作用于当前点选行），
    第 ⑥ 分组「单据维护」的全局编辑记录入口仍保留
  4 实建窗口的导航树 / 业务子菜单 / 快捷栏按钮顺序与数据源一致

运行：python -m pytest v2/tests/test_nav_bid_v356.py -q
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from v2 import __version__                                    # noqa: E402
from v2.ui.main_window_v2 import (ACTION_GROUPS, VIEW_NAMES,   # noqa: E402
                                  MainWindowV2)
from v2.ui.panels.common import PRIMARY_ACTIONS, find_action   # noqa: E402
from v2.ui.query_panel import VIEWS                           # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LEADING = ["新增招标项目", "导入投标明细", "编辑招投标"]
LEADING_FNS = ["_new_bid", "_import_bid_items", "_edit_selected"]
LEGACY_NAMES = ("询报价与招投标", "询报价 · 招投标", "询报价·招投标",
                "① 询报价", "「① 询报价 · 生成内部订单」")
UI_SOURCES = ("v2/ui/main_window_v2.py", "v2/ui/panels/common.py",
              "v2/ui/query_panel.py", "v2/ui/dialogs.py",
              "v2/ui/panels/bid_code_actions.py",
              "v2/ui/panels/views.py")


def _bid_group():
    return next(g for g in ACTION_GROUPS if g[1] == "bids")


class VersionTest(unittest.TestCase):
    """版本号四处一致：源码 / version_info / 发布清单 / 冻结包"""

    def test_01_version(self):
        self.assertEqual(__version__, "3.5.10")
        info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn("(3, 5, 10, 0)", info)
        self.assertIn("'3.5.10.0'", info)


class NamingTest(unittest.TestCase):
    """① 名称统一：数据源与用户可见的源码文案都不再出现旧名"""

    def test_02_group_title(self):
        self.assertEqual(_bid_group()[0], "招投标项目")
        titles = [g[0] for g in ACTION_GROUPS]
        self.assertEqual(len(titles), 6)
        self.assertFalse(any("询报价" in t for t in titles))

    def test_03_view_names(self):
        self.assertEqual(VIEW_NAMES[0], "① 招投标项目")
        self.assertEqual(VIEWS[0]["name"], "招投标项目")
        self.assertFalse(any("询报价" in str(v["name"]) for v in VIEWS))

    def test_04_no_legacy_display_name_in_ui_sources(self):
        for rel in UI_SOURCES:
            src = (ROOT / rel).read_text(encoding="utf-8")
            for bad in LEGACY_NAMES:
                with self.subTest(file=rel, legacy=bad):
                    self.assertNotIn(bad, src, f"{rel} 仍残留旧显示名 {bad!r}")

    def test_05_window_title_and_brand_text_use_new_name(self):
        src = (ROOT / "v2/ui/main_window_v2.py").read_text(encoding="utf-8")
        self.assertIn("招投标项目 / 询配码 / 订单 / 生产排产", src)
        self.assertIn("招投标项目 · 询配码 · 订单 · 生产排产", src)
        self.assertIn("title, _key, bid_acts = ACTION_GROUPS[0]", src)
        self.assertIn("sub_bid = m_biz.addMenu(title)", src)


class OrderTest(unittest.TestCase):
    """② 三处入口同序：新增 → 导入明细 → 编辑招投标"""

    def test_06_nav_first_three_actions(self):
        acts = _bid_group()[2]
        self.assertEqual([a[0] for a in acts[:3]], LEADING)
        self.assertEqual([a[1] for a in acts[:3]], LEADING_FNS)

    def test_07_import_appears_once_and_after_new(self):
        acts = _bid_group()[2]
        idx = [i for i, a in enumerate(acts) if a[1] == "_import_bid_items"]
        self.assertEqual(len(idx), 1, "导入投标明细不能既在第二位又留在原位置")
        self.assertEqual(idx[0], 1)

    def test_08_edit_action_does_not_switch_view(self):
        act = _bid_group()[2][2]
        self.assertEqual(len(act), 4)
        self.assertEqual(act[0], "编辑招投标")
        self.assertIsNone(act[2], "编辑招投标必须作用于当前点选行，不能切到 bids")
        self.assertEqual(find_action("_edit_selected", "bids")[0], "编辑招投标")
        self.assertTrue(act[3].strip())
        self.assertIsNone(find_action("_edit_selected", "bids")[2])

    def test_09_primary_bar_first_three(self):
        specs = PRIMARY_ACTIONS["bids"]
        self.assertEqual([fn for fn, _ in specs[:3]], LEADING_FNS)
        for fn in LEADING_FNS:
            with self.subTest(fn=fn):
                self.assertTrue(find_action(fn, "bids"))
        self.assertEqual(find_action("_new_bid", "bids")[0], "新增招标项目")
        self.assertEqual(find_action("_import_bid_items", "bids")[0], "导入投标明细")

    def test_10_business_menu_uses_single_source(self):
        """菜单不再手写一份动作清单，直接遍历 ACTION_GROUPS[0]"""
        src = (ROOT / "v2/ui/main_window_v2.py").read_text(encoding="utf-8")
        self.assertIn("title, _key, bid_acts = ACTION_GROUPS[0]", src)
        self.assertIn("sub_bid = m_biz.addMenu(title)", src)
        self.assertIn("for label, fn_name, view, tip in bid_acts:", src)
        self.assertLess(len(src.splitlines()), 900,
                        "主窗口必须守住 <900 行的架构护栏")

    def test_11_naming_rules_still_hold(self):
        """既有 v3.2.0 约束：动作名短、tooltip 完整，新增项不得破例"""
        for _title, _key, acts in ACTION_GROUPS:
            for act in acts:
                with self.subTest(action=act[0]):
                    self.assertEqual(len(act), 4)
                    self.assertLessEqual(len(act[0]), 8)
                    self.assertGreaterEqual(len(act[3]), 8)


class GlobalMaintenanceTest(unittest.TestCase):
    """③ 单据维护组仍是全局入口，其它视图照常可用"""

    def test_12_maintenance_group_keeps_edit(self):
        groups = [g for g in ACTION_GROUPS if g[1] is None]
        self.assertEqual(len(groups), 1)
        labels = [a[0] for a in groups[0][2]]
        self.assertEqual(labels, ["编辑记录", "作废单据", "删除记录", "审计留痕"])

    def test_13_edit_available_outside_bids(self):
        for view in ("codes", "orders", "production", "trace", "overview"):
            with self.subTest(view=view):
                entry = find_action("_edit_selected", view)
                self.assertEqual(entry[0], "编辑记录")
                self.assertIsNone(entry[2])
                self.assertEqual(
                    entry[3], "编辑右侧当前点选的主结果或明细行",
                    "非招投标视图必须回落到单据维护组的通用条目")


class LiveWindowTest(unittest.TestCase):
    """④ 实建窗口：导航树 / 业务菜单 / 快捷栏按钮真的按新顺序渲染"""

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
        layout = self.w.action_bar
        return [layout.itemAt(i).widget().text()
                for i in range(layout.count())
                if layout.itemAt(i).widget() is not None]

    def test_14_tree_group_and_first_children(self):
        g = self.w.action_tree.topLevelItem(0)
        self.assertIn("招投标项目", g.text(0))
        self.assertNotIn("询报价", g.text(0))
        self.assertEqual([g.child(i).text(0) for i in range(3)], LEADING)

    def test_15_window_title_and_view_badge(self):
        self.assertIn("招投标项目", self.w.windowTitle())
        self.assertNotIn("询报价", self.w.windowTitle())
        self.assertEqual(self.w.view_badge.text(), "① 招投标项目")

    def test_16_business_submenu(self):
        # 走 QMainWindow 的 QMenu 子对象树，别用 QAction.menu() 的临时包装
        # （PySide6 里那个包装会在生成器结束时就失效，报 C++ object deleted）
        from PySide6.QtWidgets import QMenu
        subs = [m for m in self.w.findChildren(QMenu)
                if m.title() == "招投标项目"]
        self.assertEqual(len(subs), 1)
        labels = [a.text() for a in subs[0].actions()]
        self.assertEqual(labels[:3], LEADING)
        self.assertEqual(labels, [a[0] for a in _bid_group()[2]],
                         "业务子菜单必须与导航数据源逐项同序")

    def test_17_action_bar_buttons(self):
        self.w.switch_view("bids")
        self.assertEqual(self._buttons()[:3], LEADING)

    def test_18_more_menu_has_leading_actions_in_order(self):
        self.w.switch_view("bids")
        widgets = [self.w.action_bar.itemAt(i).widget()
                   for i in range(self.w.action_bar.count())]
        more = next(w for w in widgets
                    if w is not None and w.objectName() == "MoreActions")
        labels = [a.text() for a in more.menu().actions()]
        self.assertEqual(labels[:3], LEADING)
        self.assertEqual(labels.count("编辑招投标"), 1,
                         "招投标分组的编辑入口已改名")
        self.assertEqual(labels.count("编辑记录"), 1,
                         "单据维护组仍保留全局编辑记录入口")


if __name__ == "__main__":
    unittest.main(verbosity=2)
