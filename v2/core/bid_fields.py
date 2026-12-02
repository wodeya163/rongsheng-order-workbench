#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
投标明细导入字段规范（v3.5.5 · 单一来源）

张哥 2026-12-02 给定的《中山粤海能源…磨煤机备件采购 JM - 导入.xlsx》表样，
表头在第 1 行、单行 15 列、数据从第 2 行开始：

    A 序号 | B 物资名称 | C 规格型号 | D 单位 | E 数量 | F 含税单价
    G 合计 | H 技术要求 | I 品牌/厂家 | J 备注（特殊要求）
    K 含税报价 | L 合计 | M 对外报价 | N 报价系数 | O 采购预算

为什么必须单独做一套解析，而不是继续用 excelio.import_rows() + 固定 8 列映射：

  1. **重复列名**：G1 与 L1 都是「合计」。list[dict] 会键冲突、后者覆盖前者；
     更糟的是旧 8 列模板里根本没有这些列，整表会被判成「未读到有效数据行」。
  2. **表头含换行**：J1 实际是「备注\\n（特殊要求）」，精确字符串匹配必然失败。
  3. **表头无样式特征**：非粗体、无底色，不能靠「首个粗体行」定位。
  4. **混排三组口径**：G/M 是公式（=F*E、=O/N），K/L 是有格式无值的占位列，
     M:O 是后追加的报价换算组，A 是 9px 宽的自增序号。
     一律按「列序号」取值并显式跳过，不做整行 15 列全量入库。
  5. **图片锚点**：B6 / K6 有两个浮动图片，部分库会把 used range 撑大；
     按「单元格值非空」扫描即可，不信任 max_row。

业务口径（沿用 v1.5，零 DDL 改动）：
    对外报价单价 = purchase_price ÷ quote_ratio
    ⇒ 本表的「采购预算」= purchase_price，「报价系数」= quote_ratio，
      「含税单价 / 对外报价」是程序算出来的参考值，不直接入库。

本模块只负责表头定位、列映射、行校验与报告；文件读取在 core/excelio.py。
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ── 15 列模板定义（顺序即业务表格顺序，不可随意调整）──────────
#
# role: core = 映射入库字段 / ref = 只读参考（兜底 + 一致性校验）
#       skip = 序号、公式派生、空占位、报价换算，一律不入库
# key : 解析中间键；core 的 key 与 BidService.add_item 参数同名
_SKIP = "_skip"


def _c(label: str, key: Optional[str], role: str, *,
       aliases: Sequence[str] = (), sample: Any = "") -> Dict[str, Any]:
    return {"label": label, "key": key, "role": role,
            "aliases": [label, *aliases], "sample": sample}


COLUMNS: List[Dict[str, Any]] = [
    _c("序号", _SKIP, "skip", aliases=("行号", "编号", "No", "NO", "项次"), sample=1),
    _c("物资名称", "product_name", "core",
       aliases=("产品名称", "物料名称", "名称", "品名", "物资名", "询价物资名称"),
       sample="导向板"),
    _c("规格型号", "spec", "core",
       aliases=("规格", "型号", "规格及型号", "物料具体情况", "物资描述"),
       sample="导向板|200MG31.11.12.07.93；材质：Cr2021，配 15 片金属垫片。"),
    _c("单位", "unit", "core", aliases=("计量单位", "单位名称"), sample="件"),
    _c("数量", "qty", "core",
       aliases=("数量(实值)", "数量（实值）", "询价数量", "采购数量", "物资数量"),
       sample=15),
    _c("含税单价", "_quote_unit_price", "ref",
       aliases=("含税销售单价", "对外报价单价", "销售单价", "报价单价"),
       sample=880.0),
    _c("合计", _SKIP, "skip",
       aliases=("金额", "行金额", "价税合计", "总价", "小计"), sample=13200.0),
    _c("技术要求", "_tech", "core",
       aliases=("技术条件", "技术要求说明", "技术标准"), sample=""),
    _c("品牌/厂家", "category", "core",
       aliases=("品牌厂家", "品牌", "厂家", "生产厂家", "类别", "品牌／厂家"),
       sample="示例厂家A"),
    _c("备注（特殊要求）", "_remark", "core",
       aliases=("备注", "备注说明", "特殊要求", "说明", "注释"), sample=""),
    _c("含税报价", _SKIP, "skip", aliases=("报价", "投标报价"), sample=""),
    _c("合计", _SKIP, "skip", aliases=("报价合计", "合计金额"), sample=""),
    _c("对外报价", _SKIP, "skip", aliases=("对外报价单价", "最终报价"), sample=880.0),
    _c("报价系数", "quote_ratio", "core",
       aliases=("报价比率", "系数", "比率", "折扣系数"), sample=0.75),
    _c("采购预算", "purchase_price", "core",
       aliases=("采购单价", "采购价", "采购成本", "含税采购单价", "预算价"),
       sample=660.0),
]

# 导出 xlsx 模板时写成公式的列（0-based 列序 → 公式模板，{r} 是 1-based 行号）
FORMULAS: Dict[int, str] = {
    6: "=F{r}*E{r}",        # G 合计 = 含税单价 × 数量
    12: "=O{r}/N{r}",       # M 对外报价 = 采购预算 ÷ 报价系数
}

# 入库字段（BidService.add_item 接受的参数名）
DB_KEYS: List[str] = ["product_name", "spec", "category", "unit", "qty",
                      "purchase_price", "quote_ratio", "remark"]
NUMERIC_KEYS = {"qty", "purchase_price", "quote_ratio"}

# 兼容旧 8 列模板的额外别名（产品名称/规格/类别/单位/数量/采购单价/报价比率/备注）
_OLD_TEMPLATE_ALIASES: Dict[str, str] = {
    "产品名称": "product_name", "产品名": "product_name",
    "规格": "spec", "类别": "category",
    "单位": "unit", "数量": "qty",
    "采购单价": "purchase_price", "采购单价¥": "purchase_price",
    "报价比率": "quote_ratio", "备注": "_remark",
}


def headers() -> List[str]:
    """导入模板表头（严格 15 列）"""
    return [c["label"] for c in COLUMNS]


def sample_rows() -> List[List[Any]]:
    """3 行示例：数值口径与张哥给的表一致，厂家/规格用泛化示例值（公开仓脱敏）"""
    base = [c["sample"] for c in COLUMNS]
    r2, r3 = list(base), list(base)
    r2[0], r2[1] = 2, "锥形罩"
    r2[2] = "锥形罩|磨煤机型号：ZGM95K-Ⅱ，图号：MG31.11.08，盖板材质 NM400。"
    r2[3], r2[4], r2[5], r2[6] = "套", 4, 2400.0, 9600.0
    r2[8], r2[12], r2[14] = "示例厂家A", 2400.0, 1800.0
    r3[0], r3[1] = 3, "旋转密封装置"
    r3[2] = "旋转密封装置|型号：AH-GZ-9908/65-ZC，含安装技术指导。"
    r3[3], r3[4], r3[5], r3[6] = "套", 10, 5500.0, 55000.0
    # 让示例自洽：含税单价 5500 = 采购预算 4125 ÷ 报价系数 0.75
    r3[8], r3[12], r3[14] = "示例厂家B", 5500.0, 4125.0
    return [base, r2, r3]


# ── 表头归一化与列定位 ──────────────────────────────────────

def _norm(name: Any) -> str:
    """去换行/空白、全角括号与斜杠归一、英文转小写。

    「备注\\n（特殊要求）」与「备注（特殊要求）」在这里必须等价。
    """
    s = str(name or "").strip()
    s = s.strip("；;，,、:：|\t\r\n ")
    s = s.replace("（", "(").replace("）", ")").replace("／", "/")
    s = re.sub(r"\s+", "", s)          # 含 \n / \r / 全角空格
    return s.lower()


def _alias_index() -> Dict[str, str]:
    idx: Dict[str, str] = {}
    for c in COLUMNS:
        for a in c["aliases"]:
            idx.setdefault(_norm(a), c["key"] or _SKIP)
    for a, key in _OLD_TEMPLATE_ALIASES.items():
        idx.setdefault(_norm(a), key)
    return idx


ALIAS_INDEX = _alias_index()


def resolve_columns(header_names: Sequence[Any]) -> Dict[str, Any]:
    """按【列序号】解析表头，天然规避 G/L 两个「合计」重名。

    返回 {colmap: {key: 列序号}, matched, skipped, ignored}；
    colmap 只保留每个 key 第一次出现的列，skip 列不进 colmap。
    """
    colmap: Dict[str, int] = {}
    matched: List[str] = []
    skipped: List[str] = []
    ignored: List[str] = []
    for i, h in enumerate(header_names):
        n = _norm(h)
        if not n:
            continue
        label = str(h).strip()
        key = ALIAS_INDEX.get(n)
        if key == _SKIP:
            skipped.append(f"{label}（第 {i + 1} 列，公式/占位，跳过）")
        elif key and key not in colmap:
            colmap[key] = i
            matched.append(label)
        elif not key:
            ignored.append(label)
    return {"colmap": colmap, "matched": matched,
            "skipped": skipped, "ignored": ignored}


def locate_header(matrix: Sequence[Sequence[Any]],
                  max_scan: int = 12) -> Dict[str, Any]:
    """在前 max_scan 行里定位真正的表头行。

    表头非粗体、无底色，不做样式启发式；只按「含物资名称 + 含数量」评分。
    找不到时返回匹配分最高的一行，让 parse_matrix() 给出明确诊断。
    """
    best: Dict[str, Any] = {"header_index": 0, "colmap": {}, "matched": [],
                            "skipped": [], "ignored": [], "header_found": False,
                            "scanned": 0}
    rows = list(matrix or [])
    if not rows:
        return best
    best_score = -1
    for i, raw in enumerate(rows[:max_scan]):
        res = resolve_columns(raw)
        cm = res["colmap"]
        has_name, has_qty = "product_name" in cm, "qty" in cm
        score = (8 if has_name else 0) + (8 if has_qty else 0) + len(cm)
        if score > best_score:
            best_score = score
            best = {"header_index": i, "colmap": cm,
                    "matched": res["matched"], "skipped": res["skipped"],
                    "ignored": res["ignored"],
                    "header_found": bool(has_name and has_qty), "scanned": i + 1}
        if has_name and has_qty:
            return best
    return best


# ── 数值 / 文本归一 ──────────────────────────────────────────

def _to_number(value: Any) -> Tuple[Optional[float], str]:
    """空值返回 None（与「填了 0」区分）；非数值给可读警告而不是丢整行"""
    if value in (None, ""):
        return None, ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), ""
    text = str(value).strip().replace(",", "").replace("，", "")
    text = text.replace("￥", "").replace("¥", "").replace("元", "")
    text = re.sub(r"(件|台|套|个|片|米|吨|Kg|kg)$", "", text).strip()
    if text == "":
        return None, ""
    if text in ("面议", "待定", "-", "—", "/", "无"):
        return 0.0, ""
    try:
        return float(text), ""
    except ValueError:
        return 0.0, f"「{value}」不是有效数字，已按 0 处理"


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _is_summary_row(name: str) -> bool:
    return bool(re.match(r"^(合\s*计|总\s*计|小\s*计|总\s*额|共\s*计|以下空白|备注[:：])",
                         name))


# ── 主解析入口 ──────────────────────────────────────────────

def parse_matrix(matrix: Sequence[Sequence[Any]],
                 max_scan: int = 12) -> Dict[str, Any]:
    """原始二维行 → 投标明细 + 逐行报告。

    返回 {items, issues, matched, skipped, ignored, mapping,
          header_row, header_found, skipped_preamble_rows, raw_count, summary}
    issues 的 row 是【文件里的真实 1-based 行号】。
    """
    rows = [list(r) for r in (matrix or [])]
    loc = locate_header(rows, max_scan)
    hi = int(loc["header_index"])
    cm: Dict[str, int] = loc["colmap"]
    issues: List[Dict[str, Any]] = []
    items: List[Dict[str, Any]] = []
    item_rows: List[int] = []                 # 每条明细对应的文件真实行号

    missing = [k for k in ("product_name", "qty") if k not in cm]
    if missing or not loc["header_found"]:
        labels = {"product_name": "物资名称", "qty": "数量"}
        issues.append({
            "row": hi + 1, "level": "error", "fatal": True,
            "reason": "第 %d 行没找到必需列：%s；请用「下载导入模板」，"
                      "或确认表头行在前 %d 行内" %
                      (hi + 1, "、".join(labels[k] for k in missing) or
                       "物资名称 / 数量", max_scan)})
    else:
        if hi:
            issues.insert(0, {
                "row": hi + 1, "level": "info", "fatal": False,
                "reason": "表头位于第 %d 行，已跳过前 %d 行标题 / 说明" % (hi + 1, hi)})

        def cell(raw: List[Any], key: str) -> Any:
            i = cm.get(key)
            return raw[i] if i is not None and i < len(raw) else None

        def warn(line_no: int, reason: str) -> None:
            issues.append({"row": line_no, "level": "warn",
                           "fatal": False, "reason": reason})

        for off, raw in enumerate(rows[hi + 1:]):
            line_no = hi + 2 + off
            if not any(v not in (None, "") for v in raw):
                continue                                  # 全空行静默跳过
            name = _text(cell(raw, "product_name"))
            if _is_summary_row(name):
                warn(line_no, f"「{name}」是汇总 / 说明行，已跳过")
                continue
            if not name:
                issues.append({"row": line_no, "level": "error", "fatal": True,
                               "reason": "物资名称为空"})
                continue

            qty, msg = _to_number(cell(raw, "qty"))
            if msg:
                warn(line_no, "数量" + msg)
            if qty is None or qty <= 0:
                issues.append({"row": line_no, "level": "error", "fatal": True,
                               "reason": "数量为空或不大于 0（投标明细数量是实值）"})
                continue

            # 采购预算 → purchase_price；报价系数 → quote_ratio（口径见模块头）
            budget, msg = _to_number(cell(raw, "purchase_price"))
            if msg:
                warn(line_no, "采购预算" + msg)
            ratio, msg = _to_number(cell(raw, "quote_ratio"))
            if msg:
                warn(line_no, "报价系数" + msg)
            quote_unit, msg = _to_number(cell(raw, "_quote_unit_price"))
            if msg:
                warn(line_no, "含税单价" + msg)

            if budget and budget > 0:
                purchase_price = budget
                if ratio is None or ratio <= 0:
                    if ratio is not None and ratio <= 0:
                        warn(line_no, "报价系数不大于 0，已按 1.0 处理")
                    ratio = 1.0
                # 参考列一致性：只提示，不拦（真实表第 4 行就有这种偏差）
                expect = budget / ratio
                if quote_unit and quote_unit > 0 and abs(quote_unit - expect) > max(
                        0.02, expect * 0.01):
                    warn(line_no,
                         f"含税单价 {quote_unit:g} 与 采购预算÷报价系数 "
                         f"{expect:.2f} 不一致；已按采购预算 {budget:g}、"
                         f"系数 {ratio:g} 导入，对外报价由程序重算")
            elif quote_unit and quote_unit > 0:
                # 简化表：只有含税单价、没有预算/系数 → 它自己就是采购单价
                purchase_price, ratio = quote_unit, 1.0
                warn(line_no, "没有「采购预算 / 报价系数」，已把含税单价 "
                              "当作采购单价、报价系数按 1.0 处理")
            else:
                purchase_price, ratio = 0.0, 1.0
                warn(line_no, "采购预算与含税单价都为空，金额按 0 导入")

            tech = _text(cell(raw, "_tech"))
            note = _text(cell(raw, "_remark"))
            if tech and note:
                remark = f"技术要求：{tech}\n备注：{note}"
            elif tech:
                remark = f"技术要求：{tech}"
            else:
                remark = note

            items.append({
                "product_name": name,
                "spec": _text(cell(raw, "spec")),      # 长文本整段原样
                "category": _text(cell(raw, "category")),
                "unit": _text(cell(raw, "unit")) or "件",
                "qty": qty,
                "purchase_price": purchase_price,
                "quote_ratio": ratio,
                "remark": remark,
            })
            item_rows.append(line_no)

    from . import fields as fdefs
    return {
        "items": items, "issues": issues, "item_rows": item_rows,
        "matched": loc["matched"], "skipped": loc["skipped"],
        "ignored": loc["ignored"], "mapping": {k: i + 1 for k, i in cm.items()},
        "header_row": hi + 1, "header_found": bool(loc["header_found"]),
        "skipped_preamble_rows": hi,
        "raw_count": max(0, len(rows) - hi - 1),
        "summary": fdefs.issue_summary(issues),
    }


def parse_dict_rows(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """兼容旧签名 excelio.map_template_rows(kind, import_rows(...))。

    import_rows() 返回 list[dict]，重复列名会互相覆盖；这里按表头顺序
    还原成二维行再走 parse_matrix()，行为与直接读文件完全一致。
    """
    if not rows:
        return {"items": [], "issues": [], "matched": [], "ignored": [],
                "header_found": False, "summary": "文件没有数据行"}
    names = [str(k) for k in rows[0].keys()]
    matrix = [names] + [[r.get(k) for k in names] for r in rows]
    return parse_matrix(matrix, max_scan=1)
