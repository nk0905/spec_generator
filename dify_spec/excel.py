"""第3段: 仕様データを Excel に書き出す。"""
from __future__ import annotations

import io
import math
import re
import unicodedata

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import diagram
from . import labels as L

FONT = "Meiryo UI"
NAVY, GRAY, LINE = "1F3A5F", "EEF2F7", "B8C2D0"
THIN = Side(style="thin", color=LINE)
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
TBD_FILL = PatternFill("solid", fgColor="FFF2CC")
MAX_PROMPT_LINES = 22
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "FWA" else 1 for c in s)


def _lines(text, col_width):
    usable = max(col_width - 2, 4)
    return sum(max(1, math.ceil(_width(x) / usable)) for x in str(text).split("\n"))


class Sheet:
    def __init__(self, wb, name, title, widths):
        self.ws, self.widths, self.row = wb.create_sheet(name), widths, 1
        ws = self.ws
        ws.sheet_view.showGridLines = False
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", 9
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.oddFooter.center.text = "&A  -  &P / &N"
        c = self.put(1, 1, title)
        c.font = Font(name=FONT, size=16, bold=True, color=NAVY)
        ws.row_dimensions[1].height = 28
        self.row = 3

    def put(self, r, c, value):
        cell = self.ws.cell(r, c)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            cell.value = value
        else:
            cell.value = CTRL.sub("", "" if value is None else str(value))
            cell.data_type = "s"          # 「=」で始まる文字列を数式にしない
        cell.font = Font(name=FONT, size=10)
        return cell

    def note(self, text):
        self.put(self.row, 1, text).font = Font(name=FONT, size=9, color="5B6575")
        self.row += 1

    def heading(self, text):
        self.put(self.row, 1, text).font = Font(name=FONT, size=12, bold=True, color=NAVY)
        self.ws.row_dimensions[self.row].height = 20
        self.row += 1
        return self.row - 1

    def header(self, names, freeze=False):
        for i, n in enumerate(names, 1):
            c = self.put(self.row, i, n)
            c.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor=NAVY)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = BORDER
        if freeze:
            self.ws.freeze_panes = self.ws.cell(self.row + 1, 1)
            self.ws.print_title_rows = f"{self.row}:{self.row}"
        self.row += 1

    def line(self, values, label_cols=0):
        h = 1
        for i, v in enumerate(values, 1):
            c = self.put(self.row, i, v)
            c.alignment = Alignment(vertical="top", wrap_text=True)
            c.border = BORDER
            if i <= label_cols:
                c.fill = PatternFill("solid", fgColor=GRAY)
            if isinstance(v, str) and L.TBD in v:
                c.fill = TBD_FILL
            h = max(h, _lines(v if v is not None else "", self.widths[i - 1]))
        self.ws.row_dimensions[self.row].height = min(409, h * 15 + 5)
        self.row += 1
        return self.row - 1

    def link(self, r, c, sheet, target):
        cell = self.ws.cell(r, c)
        cell.hyperlink = f"#'{sheet}'!{target}"
        cell.font = Font(name=FONT, size=10, color="0563C1", underline="single")


def _titles(spec, ids):
    return "\n".join(spec.by_id[i].title if i in spec.by_id else i for i in ids) or "-"


def _flow(wb, spec):
    s = Sheet(wb, "フロー図", "フロー図", [12] * 14)
    s.note("番号は「ノード一覧」のNoに対応します。配置はDifyの画面上の座標を基にしています。")
    png, w, h = diagram.render(spec)
    img = XLImage(io.BytesIO(png))
    scale = min(1, 1250 / w)
    img.width, img.height = int(w * scale), int(h * scale)
    s.ws.add_image(img, f"A{s.row + 1}")
    s.ws.page_setup.fitToHeight = 1


def _nodes(wb, spec, anchors):
    s = Sheet(wb, "ノード一覧", "ノード一覧", [6, 16, 36, 16, 44, 34, 34, 30])
    s.header(["No", "ノードID", "名称", "種別", "説明", "前のノード", "次のノード", "備考"], True)
    for n in spec.nodes:
        r = s.line([n.no, n.id, n.title, f"{n.type_label}\n（{n.type}）", n.desc or "-",
                    _titles(spec, n.prev), _titles(spec, n.next), n.note])
        s.link(r, 3, "ノード詳細", f"A{anchors[n.id]}")


def _details(wb, spec):
    s = Sheet(wb, "ノード詳細", "ノード詳細", [22, 26, 84, 54])
    anchors = {}
    for n in spec.nodes:
        anchors[n.id] = s.heading(f"{n.no}. {n.title}（{n.type_label} / {n.id}）")
        s.header(["分類", "項目", "設定値", "YAMLキー"])
        if n.desc:
            s.line(["共通", "説明", n.desc, "desc"], 2)
        for r in n.rows:
            s.line([r.group, r.item, r.value, r.key], 2)
        s.row += 1
    return anchors


def _prompts(wb, spec):
    s = Sheet(wb, "プロンプト", "プロンプト", [24, 12, 100, 48])
    s.header(["ノード", "ロール", "本文（原文）", "使用変数"], True)
    for p in spec.prompts:
        refs = "\n".join(f"{{{{#{x}#}}}}\n→ {spec.ref_name(x.split('.'))}" for x in p.refs) or "-"
        lines = p.text.split("\n")
        # 行の高さの上限（409pt）を超えないよう、長い本文は行を分ける
        for i in range(0, len(lines), MAX_PROMPT_LINES):
            first = i == 0
            s.line([p.node.title if first else "（続き）", p.role, "\n".join(lines[i:i + MAX_PROMPT_LINES]), refs if first else ""], 2)


def _findings(wb, spec):
    s = Sheet(wb, "確認事項", "確認事項", [6, 9, 32, 64, 60, 12, 30, 10])
    s.note("DSLの内容から機械的に検出した点です。不具合と断定するものではありません。")
    s.header(["No", "優先度", "対象", "検出内容", "確認したいこと", "出所", "回答", "状態"], True)
    for i, f in enumerate(spec.findings, 1):
        s.line([i, f.level, f.target, f.fact, f.question, f.origin, "", "未確認"])


SHEETS = ["フロー図", "ノード一覧", "ノード詳細", "プロンプト", "確認事項"]


def build(spec) -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    anchors = _details(wb, spec)
    _flow(wb, spec)
    _nodes(wb, spec, anchors)
    _prompts(wb, spec)
    _findings(wb, spec)
    wb._sheets = [wb[n] for n in SHEETS]
    wb.active = 0
    for ws in wb:
        ws.sheet_view.tabSelected = ws.title == SHEETS[0]
    return wb
