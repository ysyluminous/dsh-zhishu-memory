# -*- coding: utf-8 -*-
"""生成「垃圾会话候选审阅表.xlsx」：明细 + 分档汇总。数据来自素材 CSV（mem 库只读导出）。"""
import csv
import os
import pathlib

try:
    import openpyxl
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "openpyxl>=3.1.0"])
    import openpyxl

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

MAT = pathlib.Path(r"D:\code\dsh-zhishu-memory\.sheet-materials\20261207_084044\cleanup_candidates.csv")
OUT = pathlib.Path(r"D:\code\dsh-zhishu-memory\docs\review\mem-garbage-candidates-20261207.xlsx")

with open(MAT, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

HEADERS = ["序号", "对象", "命中规则", "明细", "建议分档"]
WIDTHS = {"A": 8, "B": 40, "C": 26, "D": 78, "E": 14}


def xl_color(css_hex: str) -> str:
    v = css_hex.removeprefix("#").upper()
    if len(v) != 6:
        raise ValueError(css_hex)
    return "FF" + v


XL_HEAD = xl_color("#4472C4")
XL_HEAD_TXT = xl_color("#FFFFFF")
XL_LIGHT = xl_color("#D9E2F3")
XL_SUM = xl_color("#2F5597")
XL_BORDER = xl_color("#BFBFBF")
XL_RED = xl_color("#FFC7CE")
XL_RED_TXT = xl_color("#9C0006")
XL_GREEN = xl_color("#C6EFCE")
XL_GREEN_TXT = xl_color("#006100")

thin = Side(style="thin", color=XL_BORDER)
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

wb = openpyxl.Workbook()

# ── Sheet 1: 分档汇总 ─────────────────────────────────────────────
ws1 = wb.active
ws1.title = "分档汇总"
ws1.sheet_properties.tabColor = XL_SUM

ws1["A1"] = "垃圾会话候选·分档汇总"
ws1.merge_cells("A1:C1")
ws1["A1"].font = Font(bold=True, size=14, color=XL_HEAD_TXT)
ws1["A1"].fill = PatternFill("solid", fgColor=XL_HEAD)
ws1["A1"].alignment = Alignment(horizontal="center", vertical="center")
ws1.row_dimensions[1].height = 26

for i, h in enumerate(["建议分档", "条数", "占比"], start=1):
    c = ws1.cell(row=2, column=i, value=h)
    c.font = Font(bold=True, color=XL_HEAD_TXT)
    c.fill = PatternFill("solid", fgColor=XL_HEAD)
    c.alignment = Alignment(horizontal="center", vertical="center")
    c.border = BORDER

BUCKETS = ["可直接删", "人工确认", "需人工看"]
DATA_START, DATA_END = 3, 4 + len(BUCKETS) - 1      # 3..5
TOTAL_ROW = DATA_END + 1                             # 6
for i, b in enumerate(BUCKETS):
    r = DATA_START + i
    ws1.cell(row=r, column=1, value=b).border = BORDER
    ws1.cell(row=r, column=2,
             value=f"=COUNTIF(候选明细!$E$3:$E${2 + len(rows)},A{r})").border = BORDER
    ws1.cell(row=r, column=3,
             value=f'=IF(OR($B${TOTAL_ROW}="",$B${TOTAL_ROW}=0),"",B{r}/$B${TOTAL_ROW})').border = BORDER
    ws1.cell(row=r, column=2).alignment = Alignment(horizontal="right")
    ws1.cell(row=r, column=3).number_format = "0.0%"
    ws1.cell(row=r, column=3).alignment = Alignment(horizontal="right")

ws1.cell(row=TOTAL_ROW, column=1, value="合计").font = Font(bold=True)
ws1.cell(row=TOTAL_ROW, column=2, value=f"=SUM(B{DATA_START}:B{DATA_END})").font = Font(bold=True)
ws1.cell(row=TOTAL_ROW, column=3,
         value=f'=IF(OR(B{TOTAL_ROW}="",B{TOTAL_ROW}=0),"",B{TOTAL_ROW}/B{TOTAL_ROW})').font = Font(bold=True)
for col in (1, 2, 3):
    c = ws1.cell(row=TOTAL_ROW, column=col)
    c.fill = PatternFill("solid", fgColor=XL_LIGHT)
    c.border = BORDER
    if col > 1:
        c.alignment = Alignment(horizontal="right")
ws1.cell(row=TOTAL_ROW, column=3).number_format = "0.0%"

ws1["A8"] = "口径：候选来自 mem.conv 只读扫描（0 条消息 / 消息≤2 且摘要过短 / 标题疑似测试），共 %d 条；本表不删除任何数据。" % len(rows)
ws1["A8"].alignment = Alignment(wrapText=True, vertical="top")
ws1.merge_cells("A8:C8")
ws1.row_dimensions[8].height = 30

for col, w in (("A", 16), ("B", 10), ("C", 10)):
    ws1.column_dimensions[col].width = w

# ── Sheet 2: 候选明细 ─────────────────────────────────────────────
ws2 = wb.create_sheet("候选明细")
ws2.sheet_properties.tabColor = XL_HEAD

ws2["A1"] = "垃圾会话候选明细（%d 条，待人工审阅）" % len(rows)
ws2.merge_cells("A1:E1")
ws2["A1"].font = Font(bold=True, size=13, color=XL_HEAD_TXT)
ws2["A1"].fill = PatternFill("solid", fgColor=XL_HEAD)
ws2["A1"].alignment = Alignment(horizontal="center", vertical="center")
ws2.row_dimensions[1].height = 24

HDR_ROW = 2
for i, h in enumerate(HEADERS, start=1):
    c = ws2.cell(row=HDR_ROW, column=i, value=h)
    c.font = Font(bold=True, color=XL_HEAD_TXT)
    c.fill = PatternFill("solid", fgColor=XL_HEAD)
    c.alignment = Alignment(horizontal="center", vertical="center")
    c.border = BORDER

for i, r in enumerate(rows):
    rr = HDR_ROW + 1 + i
    vals = [int(r["序号"]), r["对象"], r["命中规则"], r["明细"], r["建议分档"]]
    for j, v in enumerate(vals, start=1):
        c = ws2.cell(row=rr, column=j, value=v)
        c.border = BORDER
        if j == 1:
            c.alignment = Alignment(horizontal="center")
        elif j == 4:
            c.alignment = Alignment(wrapText=True, vertical="top")
        else:
            c.alignment = Alignment(vertical="top")

LAST = HDR_ROW + len(rows)
for col, w in WIDTHS.items():
    ws2.column_dimensions[col].width = w

ws2.freeze_panes = "A3"
ws2.auto_filter.ref = f"A{HDR_ROW}:E{LAST}"

# 分档条件格式：可直接删=绿，人工确认=黄，需人工看=红
rng = f"E{HDR_ROW + 1}:E{LAST}"
ws2.conditional_formatting.add(rng, openpyxl.formatting.rule.CellIsRule(
    operator="equal", formula=['"可直接删"'], fill=PatternFill("solid", fgColor=XL_GREEN),
    font=Font(color=XL_GREEN_TXT)))
ws2.conditional_formatting.add(rng, openpyxl.formatting.rule.CellIsRule(
    operator="equal", formula=['"人工确认"'], fill=PatternFill("solid", fgColor="FFFFEB9C"),
    font=Font(color="FF9C6500")))
ws2.conditional_formatting.add(rng, openpyxl.formatting.rule.CellIsRule(
    operator="equal", formula=['"需人工看"'], fill=PatternFill("solid", fgColor=XL_RED),
    font=Font(color=XL_RED_TXT)))

dv = DataValidation(type="list", formula1='"可直接删,人工确认,需人工看"', allow_blank=True)
ws2.add_data_validation(dv)
dv.add(rng)

wb.properties.title = "垃圾会话候选审阅表"
OUT.parent.mkdir(parents=True, exist_ok=True)
wb.save(str(OUT))
print("saved", OUT, "rows", len(rows))
