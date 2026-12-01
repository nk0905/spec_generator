"""第1段: ファイルの読み込み。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass
class Source:
    path: Path
    app: dict
    supplement: dict


def _read_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: 最上位がマッピングではありません")
    return data


def load(app_path: Path, supplement_path: Path | None) -> Source:
    app = _read_yaml(app_path)
    if not ((app.get("workflow") or {}).get("graph") or {}).get("nodes"):
        raise ValueError(f"{app_path.name}: workflow.graph.nodes がありません（ワークフロー形式のDSLが対象です）")
    supplement = {}
    if supplement_path and supplement_path.exists():
        supplement = _read_yaml(supplement_path)
    return Source(app_path, app, supplement)
