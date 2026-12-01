"""生成した Excel を開き直し、YAML の原本と照合する（model.py の整形結果は使わない）。"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml
from openpyxl import load_workbook

from .labels import NODE_TYPES, OPERATORS, fmt


def _table(ws, first):
    rows = list(ws.iter_rows(values_only=True))
    start = next(i for i, r in enumerate(rows) if r[0] == first)
    out = []
    for r in rows[start + 1:]:
        if r[0] is None or len([x for x in r if x is not None]) < 2:
            break
        out.append(r)
    return out


def _leaves(v, prefix=()):
    if isinstance(v, (dict, list)) and v:
        for k, x in (v.items() if isinstance(v, dict) else enumerate(v)):
            yield from _leaves(x, prefix + (k,))
    else:
        yield prefix, v


def _path(path):
    out = ""
    for p in path:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out


def _type(t):
    return NODE_TYPES.get(t, t)


def run(app_path: Path, xlsx: Path):
    """[(項目, 合否, 詳細)] を返す。"""
    app = yaml.safe_load(app_path.read_text(encoding="utf-8"))
    g = app["workflow"]["graph"]
    wb = load_workbook(xlsx)
    res = []

    def check(name, want, got):
        res.append((name, want == got, f"YAML={want if isinstance(want, int) else len(want)} / Excel={got if isinstance(got, int) else len(got)}"))

    nodes = {n["id"]: n["data"] for n in g["nodes"]}
    check("ノード（ID・名称）", {i: d.get("title") for i, d in nodes.items()},
          {r[1]: r[2] for r in _table(wb["ノード一覧"], "No")})
    # 接続はノード一覧の「前のノード」「次のノード」で照合する
    def title_lines(i):
        return ((nodes.get(i) or {}).get("title") or i).split("\n")

    def linked(col):
        return Counter((r[1], t) for r in _table(wb["ノード一覧"], "No") if r[col] not in (None, "-") for t in r[col].split("\n"))

    edges = g.get("edges") or []
    check("接続（前のノード）", Counter((e["target"], t) for e in edges for t in title_lines(e["source"])), linked(5))
    check("接続（次のノード）", Counter((e["source"], t) for e in edges for t in title_lines(e["target"])), linked(6))

    want = [(d["title"], p["role"], p["text"]) for d in nodes.values() if d["type"] == "llm" for p in d["prompt_template"]]
    got = []
    for title, role, text, *_ in _table(wb["プロンプト"], "ノード"):
        if title == "（続き）":
            got[-1] = (*got[-1][:2], got[-1][2] + "\n" + (text or ""))
        else:
            got.append((title, role, text or ""))
    check("プロンプト全文", sorted(want), sorted(got))

    # 設定値はキー単位で照合する（値だけの全文検索では「3」などの漏れを見逃すため）
    detail = {}
    current = None
    by_head = {f"（{_type(d['type'])} / {i}）": i for i, d in nodes.items()}
    for r in wb["ノード詳細"].iter_rows(values_only=True):
        head = r[0]
        if head and r[1] is None:
            current = next((i for h, i in by_head.items() if head.endswith(h)), current)
        elif current and r[3]:
            detail.setdefault((current, r[3]), []).append(r[2] or "")
    missing, total = [], 0

    def need(cells, value, where):
        nonlocal total
        total += 1
        if not any(value in c for c in cells):
            missing.append(where)

    for i, d in nodes.items():
        for path, v in _leaves({k: v for k, v in d.items() if k not in ("title", "type", "selected")}):
            key = _path(path)
            last = path[-1]
            if key == "desc" and not v:
                continue
            if d["type"] == "if-else" and path[0] == "cases":
                if last == "id":
                    continue                            # 内部ID
                if "conditions" in path and last in ("value", "comparison_operator"):
                    key = f"cases[{path[1]}].conditions"
                    v = OPERATORS.get(v, v) if last == "comparison_operator" else v
                elif "variable_selector" in path:
                    continue                            # 表示名に変換済み
            if d["type"] == "llm" and path[0] == "prompt_template":
                continue                                # プロンプト全文で照合済み
            # リストを1セルにまとめている項目は、親のキーで探す
            cells = detail.get((i, key)) or detail.get((i, _path(path[:-1]))) or []
            need(cells, fmt(v), f"{i}:{key}")
    res.append(("設定値（キー単位）", not missing, f"{total}件中 漏れ{len(missing)}件 {missing[:5] if missing else ''}"))
    return res
