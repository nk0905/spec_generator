"""第2段: DSL を仕様データへ整形する（Excel には依存しない）。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import labels as L
from .loader import Source

REF = re.compile(r"\{\{#([^#{}]+)#\}\}")
# 画面表示やDify内部の管理にだけ使う項目。仕様には出さない。
COMMON_KEYS = ("title", "type", "desc", "selected")


def flatten(value, prefix=()):
    """末端の値を (パス, 値) で列挙する。空のリスト・辞書も末端として扱う。"""
    if isinstance(value, dict) and value:
        for k, v in value.items():
            yield from flatten(v, prefix + (k,))
    elif isinstance(value, list) and value:
        for i, v in enumerate(value):
            yield from flatten(v, prefix + (i,))
    else:
        yield prefix, value


def path_str(path) -> str:
    out = ""
    for p in path:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out


@dataclass
class Row:
    group: str
    item: str
    value: str
    key: str


@dataclass
class Node:
    no: int
    id: str
    type: str
    title: str
    desc: str
    raw: dict
    data: dict
    note: str = ""
    prev: list = field(default_factory=list)
    next: list = field(default_factory=list)
    rows: list = field(default_factory=list)

    @property
    def type_label(self):
        return L.NODE_TYPES.get(self.type, self.type)

    @property
    def supported(self):
        return self.type in FORMATTERS


@dataclass
class Edge:
    no: int
    id: str
    source: str
    handle: str
    target: str
    label: str
    condition: str


@dataclass
class Variable:
    kind: str
    ref: str
    name: str
    type: str
    detail: str
    used_by: list


@dataclass
class Prompt:
    node: Node
    role: str
    text: str
    refs: list


@dataclass
class Dataset:
    id: str
    name: str
    description: str
    used_by: list


@dataclass
class Finding:
    level: str
    target: str
    fact: str
    question: str
    origin: str = "自動検出"


class Reader:
    """参照したパスを記録し、読み残しを後から取り出せるようにする。"""

    def __init__(self, data):
        self.data, self.taken = data, [(k,) for k in COMMON_KEYS]

    def get(self, *path, default=None):
        self.taken.append(path)
        cur = self.data
        for p in path:
            try:
                cur = cur[p]
            except (KeyError, IndexError, TypeError):
                return default
        return cur

    def has(self, *path):
        cur = self.data
        for p in path:
            try:
                cur = cur[p]
            except (KeyError, IndexError, TypeError):
                return False
        return True

    def rest(self):
        for path, v in flatten(self.data):
            if not any(path[:len(t)] == t for t in self.taken):
                yield path, v


class Spec:
    def __init__(self, src: Source):
        self.src, self.app = src, src.app
        self.sup = src.supplement
        self.wf = self.app["workflow"]
        self._build_nodes()
        self._build_edges()
        for n in self.nodes:
            n.rows = self._node_rows(n)
        self.prompts = self._prompts()
        self.datasets = self._datasets()
        self.variables = self._variables()
        self.findings = self._findings()

    # ---- ノードと接続 ----
    def _build_nodes(self):
        graph = self.wf["graph"]
        raw = {n["id"]: n for n in graph["nodes"]}
        self.raw_edges = graph.get("edges") or []

        def pos(nid):
            p = raw[nid].get("positionAbsolute") or raw[nid].get("position") or {}
            return (p.get("y", 0), p.get("x", 0))

        succ, indeg = {i: [] for i in raw}, {i: 0 for i in raw}
        for e in self.raw_edges:
            if e["source"] in raw and e["target"] in raw:
                succ[e["source"]].append(e["target"])
                indeg[e["target"]] += 1
        # 処理順（トポロジカル順、同順位は画面の上から）
        ready, order = sorted((i for i in raw if indeg[i] == 0), key=pos), []
        while ready:
            i = ready.pop(0)
            order.append(i)
            for t in succ[i]:
                indeg[t] -= 1
                if indeg[t] == 0:
                    ready.append(t)
            ready.sort(key=pos)
        order += sorted((i for i in raw if i not in order), key=pos)

        notes = self.sup.get("node_notes") or {}
        self.nodes = []
        for no, i in enumerate(order, 1):
            d = raw[i].get("data") or {}
            self.nodes.append(Node(no, i, d.get("type", "?"), d.get("title") or i, d.get("desc") or "",
                                   raw[i], d, notes.get(i) or ""))
        self.by_id = {n.id: n for n in self.nodes}

    def _build_edges(self):
        order = {n.id: n.no for n in self.nodes}

        def key(e):
            return (order.get(e["source"], 999), self._handle_index(e), order.get(e["target"], 999))

        self.edges = []
        for no, e in enumerate(sorted(self.raw_edges, key=key), 1):
            label, cond = self._branch(e)
            self.edges.append(Edge(no, e.get("id", ""), e["source"], str(e.get("sourceHandle") or ""),
                                   e["target"], label, cond))
            if e["source"] in self.by_id and e["target"] in self.by_id:
                self.by_id[e["source"]].next.append(e["target"])
                self.by_id[e["target"]].prev.append(e["source"])

    def _cases(self, node):
        return node.data.get("cases") or []

    def _handle_index(self, e):
        src, h = self.by_id.get(e["source"]), str(e.get("sourceHandle"))
        if src and src.type == "if-else":
            ids = [str(c.get("case_id") or c.get("id")) for c in self._cases(src)]
            return ids.index(h) if h in ids else len(ids)
        return 0

    def _branch(self, e):
        src, h = self.by_id.get(e["source"]), str(e.get("sourceHandle") or "")
        if not src or src.type != "if-else":
            return ("", "") if h in ("", "source") else (h, "")
        for i, c in enumerate(self._cases(src)):
            if str(c.get("case_id") or c.get("id")) == h:
                return ("IF" if i == 0 else f"ELIF {i}"), self.case_text(c)
        return ("ELSE", "上記のいずれにも該当しない") if h == "false" else (h, "")

    # ---- 変数参照 ----
    def ref_name(self, parts) -> str:
        parts = [str(p) for p in parts]
        if parts == ["context"]:
            return "コンテキスト（検索結果）"
        head, rest = parts[0], parts[1:]
        if head in L.NAMESPACES:
            name = ".".join(rest)
            if head == "sys":
                name = L.SYSTEM_VARS.get(name, name)
            return f"{L.NAMESPACES[head]}.{name}"
        node = self.by_id.get(head)
        if not node:
            return ".".join(parts)
        var = ".".join(rest)
        name = L.OUTPUT_VARS.get((node.type, var), var)
        if node.type == "start":
            for v in node.data.get("variables") or []:
                if v.get("variable") == var:
                    name = v.get("label") or var
        return f"{node.title}.{name}"

    def ref(self, selector) -> str:
        if not selector:
            return L.fmt(selector)
        return f"{self.ref_name(selector)}（{'.'.join(map(str, selector))}）"

    def text_refs(self, text):
        return list(dict.fromkeys(m.group(1) for m in REF.finditer(text or "")))

    def condition_text(self, c):
        op = c.get("comparison_operator")
        jp = L.OPERATORS.get(op, op)
        left = self.ref_name(c.get("variable_selector") or ["?"])
        if op in L.UNARY_OPERATORS:
            return f"{left} {jp}"
        return f"{left} が「{L.fmt(c.get('value'))}」{jp}"

    def case_text(self, case):
        joiner = "\nまたは " if case.get("logical_operator") == "or" else "\nかつ "
        return joiner.join(self.condition_text(c) for c in case.get("conditions") or [])

    def _node_rows(self, node):
        r = Reader(node.data)
        rows = FORMATTERS[node.type](self, r) if node.type in FORMATTERS else []
        group = "その他の設定" if node.supported else "設定（未対応種別・原文のまま）"
        rows += [Row(group, path_str(p), L.fmt(v), path_str(p)) for p, v in r.rest()]
        return rows

    # ---- 一覧 ----
    def _prompts(self):
        out = []
        for n in self.nodes:
            t = n.data.get("prompt_template")
            if n.type != "llm" or not t:
                continue
            for p in (t if isinstance(t, list) else [t]):
                text = p.get("text") or p.get("jinja2_text") or ""
                out.append(Prompt(n, p.get("role") or "-", text, self.text_refs(text)))
        return out

    def _datasets(self):
        info, found = self.sup.get("datasets") or {}, {}
        for n in self.nodes:
            for d in n.data.get("dataset_ids") or []:
                found.setdefault(d, []).append(n)
        out = []
        for d, used in found.items():
            i = info.get(d) or {}
            out.append(Dataset(d, i.get("name") or "", i.get("description") or "", used))
        return out

    def _collect_refs(self):
        """ノードごとの参照 {(先頭, 変数...): [ノード]} を集める。"""
        heads, refs = set(self.by_id) | set(L.NAMESPACES), {}

        def walk(v, node):
            if isinstance(v, dict):
                for x in v.values():
                    walk(x, node)
            elif isinstance(v, list):
                if len(v) >= 2 and all(isinstance(x, str) for x in v) and v[0] in heads:
                    add(tuple(v), node)
                else:
                    for x in v:
                        walk(x, node)
            elif isinstance(v, str):
                for m in REF.finditer(v):
                    p = tuple(m.group(1).split("."))
                    if p[0] in heads:
                        add(p, node)

        def add(p, node):
            lst = refs.setdefault(p, [])
            if node not in lst:
                lst.append(node)

        for n in self.nodes:
            walk({k: v for k, v in n.data.items() if k != "dataset_ids"}, n)
        return refs

    def _variables(self):
        refs, out, done = self._collect_refs(), [], set()

        def used(p):
            done.add(p)
            return refs.get(p, [])

        for n in self.nodes:
            if n.type == "start":
                for v in n.data.get("variables") or []:
                    detail = "必須" if v.get("required") else "任意"
                    if v.get("options"):
                        detail += "\n選択肢: " + " / ".join(map(str, v["options"]))
                    if v.get("max_length") is not None:
                        detail += f"\n最大文字数: {v['max_length']}"
                    out.append(Variable("入力", f"{n.id}.{v['variable']}", v.get("label") or "",
                                        L.INPUT_TYPES.get(v.get("type"), v.get("type")), detail,
                                        used((n.id, v["variable"]))))
        for kind, ns, key in (("会話", "conversation", "conversation_variables"),
                              ("環境", "env", "environment_variables")):
            for v in self.wf.get(key) or []:
                secret = v.get("value_type") == "secret"
                detail = "値: " + ("（秘匿のため非表示）" if secret else L.fmt(v.get("value")))
                if v.get("description"):
                    detail = f"{v['description']}\n{detail}"
                out.append(Variable(kind, f"{ns}.{v['name']}", v["name"], v.get("value_type") or "",
                                    detail, used((ns, v["name"]))))
        for p, nodes in refs.items():
            if p in done:
                continue
            kind = "システム" if p[0] == "sys" else "未定義" if p[0] in L.NAMESPACES else "ノード出力"
            node = self.by_id.get(p[0])
            vtype = (node.data.get("output_type") or "") if node else ""
            out.append(Variable(kind, ".".join(p), self.ref_name(p), vtype, "", nodes))
        rank = ["入力", "会話", "環境", "システム", "ノード出力", "未定義"]
        return sorted(out, key=lambda v: rank.index(v.kind))

    # ---- 確認事項 ----
    def _findings(self):
        out = []
        start_vars = {(n.id, v["variable"]): v for n in self.nodes if n.type == "start"
                      for v in n.data.get("variables") or []}
        # 分岐条件と選択肢の突き合わせ
        for n in self.nodes:
            if n.type != "if-else":
                continue
            conds = [c for case in self._cases(n) for c in case.get("conditions") or []]
            sels = {tuple(c.get("variable_selector") or ()) for c in conds}
            simple = all(len(c.get("conditions") or []) == 1 for c in self._cases(n))
            if not (len(sels) == 1 and simple and all(c.get("comparison_operator") in ("is", "=") for c in conds)):
                continue
            var = start_vars.get(next(iter(sels)))
            if not var or var.get("type") != "select":
                continue
            opts, vals = set(var.get("options") or []), {c.get("value") for c in conds}
            if vals - opts:
                out.append(Finding("高", n.title, "分岐条件の値が選択肢にありません: " + " / ".join(sorted(map(str, vals - opts))),
                                   "選択肢と分岐条件の表記を揃える必要はありませんか。"))
            if opts - vals:
                out.append(Finding("中", n.title, "専用の分岐がない選択肢があります: " + " / ".join(sorted(map(str, opts - vals))),
                                   "ELSE分岐で処理する意図でよいですか。"))
            elses = [e for e in self.edges if e.source == n.id and e.label == "ELSE"]
            if opts <= vals and var.get("required") and elses:
                t = "、".join(self.by_id[e.target].title for e in elses if e.target in self.by_id)
                out.append(Finding("低", n.title,
                                   f"「{var.get('label')}」は必須のセレクトで、全選択肢に分岐があります。ELSE（{t}）は通常の画面操作では到達しない可能性があります。",
                                   "ELSE分岐は保険として残す意図でよいですか。到達条件（API呼び出しなど）を想定していますか。"))
        # 知識検索の設定差
        krs = [n for n in self.nodes if n.type == "knowledge-retrieval"]
        flat = {n.id: dict(flatten(n.data.get("multiple_retrieval_config") or {})) for n in krs}
        for k in sorted({k for f in flat.values() for k in f}, key=str):
            groups = {}
            for n in krs:
                v = L.fmt(flat[n.id][k]) if k in flat[n.id] else "項目なし"
                groups.setdefault(v, []).append(n.title)
            if len(groups) > 1:
                fact = "\n".join(f"・{v}: {'、'.join(t)}" for v, t in groups.items())
                out.append(Finding("低", "知識検索ノード", f"{path_str(k)} の設定がノード間で異なります。\n{fact}",
                                   "意図した差異ですか。揃える場合はDifyの画面で設定を保存し直してください。"))
        weak = [n for n in krs if (n.data.get("multiple_retrieval_config") or {}).get("reranking_enable") is False
                and (n.data["multiple_retrieval_config"]).get("score_threshold") is None]
        if weak:
            out.append(Finding("中", "、".join(n.title for n in weak), "リランキングが無効で、スコア閾値も未設定です。",
                               "関連度の低い検索結果もLLMに渡る可能性があります。意図した設定ですか。"))
        # LLM
        chat = (self.app.get("app") or {}).get("mode") == "advanced-chat"
        for n in self.nodes:
            if n.type != "llm":
                continue
            if chat and not n.data.get("memory"):
                out.append(Finding("中", n.title, "会話メモリ（memory）が未設定です。",
                                   "LLMに会話履歴が渡らない設定に見えます。「それについて詳しく」のような続きの質問に答えられなくてもよいですか。"))
            if not n.data.get("error_strategy") and not (n.data.get("retry_config") or {}).get("retry_enabled"):
                out.append(Finding("中", n.title, "エラー処理・リトライの設定がDSLにありません。",
                                   "モデル呼び出しが失敗したときの動作と、利用者への表示を確認してください。"))
        cite = ((self.wf.get("features") or {}).get("retriever_resource") or {}).get("enabled")
        for p in self.prompts:
            if not cite and re.search(r"ドキュメント名|文書名|参照[:：]", p.text):
                out.append(Finding("中", f"{p.node.title}（{p.role}）",
                                   "プロンプトは根拠のドキュメント名の記載を求めていますが、引用と帰属の表示（retriever_resource）は無効です。",
                                   "コンテキストにドキュメント名が渡り、正しい名称が回答に出るかを実機で確認してください。"))
        # 構造
        seen, stack = set(), [n.id for n in self.nodes if n.type == "start"]
        while stack:
            i = stack.pop()
            if i not in seen:
                seen.add(i)
                stack += self.by_id[i].next
        for n in self.nodes:
            if n.id not in seen and not n.raw.get("parentId"):
                out.append(Finding("高", n.title, "開始ノードから到達できないノードです。", "不要なノードですか。接続漏れですか。"))
            if not n.supported:
                out.append(Finding("低", n.title, f"種別 {n.type} は整形に未対応のため、設定を原文のまま出力しています。",
                                   "見やすい整形が必要であれば、変換関数を追加してください。"))
        for v in self.variables:
            if v.kind == "未定義":
                out.append(Finding("高", v.ref, "定義が見当たらない変数が参照されています。", "変数名の誤りではありませんか。"))
        missing = [d for d in self.datasets if not d.name]
        if missing:
            out.append(Finding("中", "ナレッジ", f"ナレッジ {len(missing)} 件の名称が不明です（DSLには識別子だけが含まれます）。",
                               "名称を確認し、supplement.yaml の datasets に記入してください。"))
        stale = set(self.sup.get("datasets") or {}) - {d.id for d in self.datasets}
        if stale:
            out.append(Finding("低", "supplement.yaml", f"DSLに存在しないナレッジIDが {len(stale)} 件残っています。", "不要であれば削除してください。"))
        for f in self.sup.get("findings") or []:
            out.append(Finding(f.get("level") or "-", f.get("target") or "", f.get("fact") or "",
                               f.get("question") or "", "手動追加"))
        return sorted(out, key=lambda f: "高中低".find(f.level) if f.level in "高中低" else 9)


# ---- ノード種別ごとの変換 ----
def _start(spec, r):
    rows = []
    for i, _ in enumerate(r.data.get("variables") or []):
        b = ("variables", i)
        g = f"入力項目 {i + 1}"
        for k, name in (("variable", "変数名"), ("label", "表示名"), ("type", "型"), ("required", "必須"),
                        ("max_length", "最大文字数"), ("default", "初期値"), ("options", "選択肢")):
            if not r.has(*b, k):
                continue
            v = r.get(*b, k)
            if k == "type":
                text = f"{L.INPUT_TYPES.get(v, v)}（{v}）"
            elif k == "options" and v:
                text = "\n".join(f"・{o}" for o in v)
            else:
                text = L.fmt(v)
            rows.append(Row(g, name, text, path_str(b + (k,))))
    return rows


def _if_else(spec, r):
    rows = []
    for i, c in enumerate(r.data.get("cases") or []):
        g = "IF" if i == 0 else f"ELIF {i}"
        rows.append(Row(g, "条件", spec.case_text(c), f"cases[{i}].conditions"))
        for k, name in (("case_id", "分岐ID"), ("logical_operator", "条件の結合")):
            if k in c:
                v = r.get("cases", i, k)
                text = {"and": "すべて満たす（and）", "or": "いずれかを満たす（or）"}.get(v, L.fmt(v)) if k == "logical_operator" else L.fmt(v)
                rows.append(Row(g, name, text, f"cases[{i}].{k}"))
        r.get("cases", i, "id")
        for j, cond in enumerate(c.get("conditions") or []):
            for k in ("id", "comparison_operator", "value", "variable_selector"):
                r.get("cases", i, "conditions", j, k)
            if "varType" in cond:
                rows.append(Row(g, f"条件{j + 1}の型", L.fmt(r.get("cases", i, "conditions", j, "varType")),
                                f"cases[{i}].conditions[{j}].varType"))
    rows.append(Row("ELSE", "条件", "上記のいずれにも該当しない", "（既定の分岐）"))
    return rows


def _knowledge(spec, r):
    rows = [Row("検索", "検索クエリ", spec.ref(r.get("query_variable_selector")), "query_variable_selector")]
    mode = r.get("retrieval_mode")
    rows.append(Row("検索", "検索方式", {"multiple": "マルチパス検索（multiple）", "single": "N選1検索（single）"}.get(mode, L.fmt(mode)), "retrieval_mode"))
    names = {"top_k": "取得件数（Top K）", "score_threshold": "スコア閾値", "score_threshold_enabled": "スコア閾値の使用",
             "reranking_enable": "リランキング", "reranking_mode": "リランキング方式"}
    for k, name in names.items():
        p = ("multiple_retrieval_config", k)
        if r.has(*p):
            rows.append(Row("検索", name, L.fmt(r.get(*p)), path_str(p)))
    info = spec.sup.get("datasets") or {}
    for i, d in enumerate(r.get("dataset_ids") or []):
        name = (info.get(d) or {}).get("name") or L.TBD
        rows.append(Row("ナレッジ", f"ナレッジ {i + 1}", f"{name}\nID: {d}", f"dataset_ids[{i}]"))
    return rows


def _aggregator(spec, r):
    rows = [Row("出力", "出力の型", L.fmt(r.get("output_type")), "output_type")]
    rows += [Row("集約対象", f"変数 {i + 1}", spec.ref(v), f"variables[{i}]") for i, v in enumerate(r.get("variables") or [])]
    return rows


def _llm(spec, r):
    rows = []
    for k, name in (("provider", "プロバイダー"), ("name", "モデル"), ("mode", "モード")):
        if r.has("model", k):
            rows.append(Row("モデル", name, L.fmt(r.get("model", k)), f"model.{k}"))
    params = {"temperature": "Temperature", "max_tokens": "最大トークン数", "top_p": "Top P"}
    for k in (r.data.get("model") or {}).get("completion_params") or {}:
        rows.append(Row("モデル", params.get(k, k), L.fmt(r.get("model", "completion_params", k)), f"model.completion_params.{k}"))
    if r.has("context"):
        rows.append(Row("コンテキスト", "使用", L.fmt(r.get("context", "enabled")), "context.enabled"))
        rows.append(Row("コンテキスト", "参照変数", spec.ref(r.get("context", "variable_selector")), "context.variable_selector"))
    if r.has("memory") and r.data["memory"] is None:
        rows.append(Row("会話", "メモリ", L.fmt(r.get("memory")), "memory"))
    if r.has("vision", "enabled"):
        rows.append(Row("画像", "ビジョン", L.fmt(r.get("vision", "enabled")), "vision.enabled"))
    t = r.data.get("prompt_template")
    for i, p in enumerate(t if isinstance(t, list) else []):
        for k in ("id", "edition_type", "role", "text"):
            r.get("prompt_template", i, k)
        rows.append(Row("プロンプト", p.get("role") or "-", "「プロンプト」シートを参照", f"prompt_template[{i}]"))
    return rows


def _answer(spec, r):
    text = r.get("answer") or ""
    rows = [Row("出力", "回答テンプレート", text, "answer")]
    rows += [Row("出力", "使用変数", spec.ref(x.split(".")), "answer") for x in spec.text_refs(text)]
    return rows


FORMATTERS = {"start": _start, "if-else": _if_else, "knowledge-retrieval": _knowledge,
              "variable-aggregator": _aggregator, "llm": _llm, "answer": _answer}
