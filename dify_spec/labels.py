"""表示用の日本語ラベル。"""

TBD = "（要記入）"

NODE_TYPES = {
    "start": "開始", "if-else": "条件分岐", "knowledge-retrieval": "知識検索",
    "variable-aggregator": "変数集約", "llm": "LLM", "answer": "回答", "end": "終了",
    "code": "コード実行", "http-request": "HTTPリクエスト", "template-transform": "テンプレート",
    "question-classifier": "質問分類", "parameter-extractor": "パラメータ抽出", "tool": "ツール",
    "iteration": "イテレーション", "loop": "ループ", "assigner": "変数代入",
    "document-extractor": "テキスト抽出", "list-operator": "リスト処理", "agent": "エージェント",
}

OPERATORS = {
    "is": "と等しい", "is not": "と等しくない", "contains": "を含む", "not contains": "を含まない",
    "start with": "で始まる", "end with": "で終わる", "empty": "が空", "not empty": "が空でない",
    "=": "＝", "≠": "≠", ">": "＞", "<": "＜", "≥": "≧", "≤": "≦", "in": "のいずれか", "not in": "のいずれでもない",
}
UNARY_OPERATORS = {"empty", "not empty", "null", "not null", "exists", "not exists"}

INPUT_TYPES = {"text-input": "短文", "paragraph": "段落", "select": "セレクト", "number": "数値",
               "file": "ファイル", "file-list": "ファイルリスト", "checkbox": "チェックボックス"}

SYSTEM_VARS = {"query": "ユーザー入力", "files": "アップロードファイル", "conversation_id": "会話ID",
               "user_id": "ユーザーID", "dialogue_count": "対話回数", "app_id": "アプリID",
               "workflow_id": "ワークフローID", "workflow_run_id": "実行ID"}

OUTPUT_VARS = {("llm", "text"): "生成テキスト", ("knowledge-retrieval", "result"): "検索結果",
               ("variable-aggregator", "output"): "集約結果"}

NAMESPACES = {"sys": "システム", "env": "環境変数", "conversation": "会話変数"}


def fmt(value) -> str:
    """値を日本語の表示文字列にする。"""
    if value is None:
        return "未設定（null）"
    if value is True:
        return "有効（true）"
    if value is False:
        return "無効（false）"
    if value == "":
        return "（空）"
    if value == [] or value == {}:
        return "なし"
    return str(value)
