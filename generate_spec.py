#!/usr/bin/env python3
"""Dify の app.yaml から Excel 仕様書を生成する。"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from dify_spec import excel, loader, verify
from dify_spec.model import Spec

HERE = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("app", nargs="?", type=Path, default=HERE.parent / "app.yaml", help="DSLファイル（既定: 1つ上のapp.yaml）")
    ap.add_argument("-s", "--supplement", type=Path, default=HERE / "supplement.yaml", help="補足ファイル")
    ap.add_argument("-o", "--output", type=Path, help="出力先（既定: DSLと同じ場所の <アプリ名>_仕様書.xlsx）")
    ap.add_argument("-f", "--force", action="store_true", help="既存の出力ファイルを上書きする")
    a = ap.parse_args()

    try:
        src = loader.load(a.app.resolve(), a.supplement)
    except (OSError, ValueError, loader.yaml.YAMLError) as e:
        print(f"読み込みに失敗しました: {e}", file=sys.stderr)
        return 2
    name = re.sub(r'[\\/:*?"<>|]', "_", (src.app.get("app") or {}).get("name") or a.app.stem)
    out = a.output or src.path.parent / f"{name}_仕様書.xlsx"
    if out.exists() and not a.force:
        print(f"{out} は既に存在します。Excelに直接書いた内容は失われます。上書きする場合は --force を付けてください。", file=sys.stderr)
        return 2

    spec = Spec(src)
    excel.build(spec).save(out)
    print(f"出力: {out}")
    ok = True
    for item, passed, detail in verify.run(src.path, out):
        ok &= passed
        print(f"  [{'OK' if passed else 'NG'}] {item}: {detail}")
    print(f"確認事項: {len(spec.findings)}件")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
