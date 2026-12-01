"""フロー図を PNG にする。"""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = [
    "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc", "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "C:/Windows/Fonts/meiryo.ttc", "C:/Windows/Fonts/YuGothM.ttc", "C:/Windows/Fonts/msgothic.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]
COLORS = {"start": "#2F6FDE", "if-else": "#C77700", "knowledge-retrieval": "#1B8A5A",
          "variable-aggregator": "#0B7C8C", "llm": "#6B4FC9", "answer": "#B8405E", "end": "#B8405E"}
S = 2          # 描画倍率
BW, BH = 190, 84
MARGIN = 30


def _font(size):
    for p in FONTS:
        if Path(p).exists():
            return ImageFont.truetype(p, size * S)
    raise RuntimeError("日本語フォントが見つかりません。diagram.py の FONTS にパスを追加してください。")


def _wrap(draw, text, font, width, lines):
    out, cur = [], ""
    for ch in text:
        if cur and draw.textlength(cur + ch, font=font) > width:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][:-1] + "…"
    return out


def render(spec) -> tuple[bytes, int, int]:
    """(PNG, 表示幅, 表示高さ) を返す。"""
    def pos(n):
        p = n.raw.get("positionAbsolute") or n.raw.get("position") or {}
        return p.get("x", 0), p.get("y", 0) + (n.raw.get("height") or 0) / 2

    pts = {n.id: pos(n) for n in spec.nodes}
    x0, y0 = min(p[0] for p in pts.values()), min(p[1] for p in pts.values())
    sx, sy = 0.9, 0.62
    xy = {i: (MARGIN + (x - x0) * sx, MARGIN + (y - y0) * sy) for i, (x, y) in pts.items()}
    w = int(max(x for x, _ in xy.values()) + BW + MARGIN)
    h = int(max(y for _, y in xy.values()) + BH + MARGIN)
    img = Image.new("RGB", (w * S, h * S), "white")
    d = ImageDraw.Draw(img)
    f_title, f_small = _font(13), _font(11)

    labels = []
    for e in spec.edges:
        if e.source not in xy or e.target not in xy:
            continue
        outs = [o for o in spec.edges if o.source == e.source]
        ins = sorted((o for o in spec.edges if o.target == e.target), key=lambda o: xy.get(o.source, (0, 0))[1])
        outs.sort(key=lambda o: xy.get(o.target, (0, 0))[1])
        x1 = xy[e.source][0] + BW
        y1 = xy[e.source][1] + BH * (outs.index(e) + 1) / (len(outs) + 1)
        x2 = xy[e.target][0]
        y2 = xy[e.target][1] + BH * (ins.index(e) + 1) / (len(ins) + 1)
        c = max(40, abs(x2 - x1) / 2)
        line = []
        for k in range(41):
            t = k / 40
            a, b, cc, dd = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            line.append(((a * x1 + b * (x1 + c) + cc * (x2 - c) + dd * x2) * S, (a * y1 + b * y1 + cc * y2 + dd * y2) * S))
        d.line(line, fill="#7A8699", width=2 * S, joint="curve")
        d.polygon([(x2 * S, y2 * S), ((x2 - 9) * S, (y2 - 5) * S), ((x2 - 9) * S, (y2 + 5) * S)], fill="#7A8699")
        if e.label:
            labels.append((line[26], e.label))
    for (x, y), text in labels:
        tw = d.textlength(text, font=f_small)
        d.rounded_rectangle((x - tw / 2 - 6 * S, y - 9 * S, x + tw / 2 + 6 * S, y + 9 * S), 5 * S, fill="#FFF3DC", outline="#C77700")
        d.text((x, y), text, font=f_small, fill="#7A4900", anchor="mm")
    for n in spec.nodes:
        x, y = xy[n.id]
        col = COLORS.get(n.type, "#5B6575")
        d.rounded_rectangle((x * S, y * S, (x + BW) * S, (y + BH) * S), 8 * S, fill="white", outline=col, width=2 * S)
        d.rounded_rectangle((x * S, y * S, (x + BW) * S, (y + 25) * S), 8 * S, fill=col)
        d.rectangle((x * S, (y + 15) * S, (x + BW) * S, (y + 25) * S), fill=col)
        d.text(((x + 10) * S, (y + 13) * S), f"{n.no}  {n.type_label}", font=f_small, fill="white", anchor="lm")
        lines = _wrap(d, n.title, f_title, (BW - 20) * S, 2)
        for i, t in enumerate(lines):
            d.text(((x + 10) * S, (y + 54 + (i - (len(lines) - 1) / 2) * 20) * S), t, font=f_title, fill="#1F2937", anchor="lm")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue(), w, h
