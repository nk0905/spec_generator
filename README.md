# Dify 仕様書ジェネレーター

`app.yaml` と `supplement.yaml` から Excel 仕様書を生成します。
出力するシートは、フロー図・ノード一覧・ノード詳細・プロンプト・確認事項の5つです。

# Windows 作業環境構築手順

## 1. 必要なもの

| 項目 | 内容 |
|---|---|
| Python | 3.10以上 |
| インターネット接続 | 初回のPythonとライブラリのインストール時のみ |
| Excelなど | 出力された `.xlsx` の閲覧用（生成自体には不要） |

## 2. Pythonのインストール（初回のみ）

1. [python.org](https://www.python.org/downloads/windows/) からPython 3.10以上をインストールします。インストーラーに **「Add python.exe to PATH」** が表示されたら、チェックを入れます。
2. コマンドプロンプトを開き直し、バージョンが表示されることを確認します。

   ```bat
   py --version
   ```

   `py` が見つからない場合は、以降の `py` を**すべて** `python` に置き換えてください。

## 3. ファイルの配置

次の構成でコピーします（`C:\work\dify` は例です）。

```
C:\work\dify\
├─ app.yaml                 （Difyから出力したDSL）
└─ spec_generator\
   ├─ generate_spec.py
   ├─ requirements.txt
   ├─ supplement.yaml       （任意：補足情報）
   └─ dify_spec\            （フォルダごと）
      ├─ __init__.py
      ├─ diagram.py
      ├─ excel.py
      ├─ labels.py
      ├─ loader.py
      ├─ model.py
      └─ verify.py
```

- Macの `.venv` と `__pycache__` はコピー不要です。
- 以前のファイルをコピー済みの場合は、`generate_spec.py` と `dify_spec` を**両方とも**入れ替えます。

## 4. ライブラリのインストール（初回のみ）

```bat
cd /d C:\work\dify\spec_generator
py -m pip install -r requirements.txt
```

次のコマンドで `OK` と表示されれば、環境構築は完了です。

```bat
py -c "import yaml, openpyxl, PIL; print('OK')"
```

## 5. 実行（毎回）

```bat
cd /d C:\work\dify\spec_generator
py generate_spec.py
```

| やりたいこと | コマンド |
|---|---|
| 既存の仕様書を上書きする（**Excelに手書きした内容は消えます**） | `py generate_spec.py --force` |
| 別のアプリを指定する | `py generate_spec.py "C:\path\app.yaml" -s "補足.yaml" -o "出力.xlsx"` |

## 6. 結果の確認

1. 画面に次の5項目が表示され、すべて `[OK]` であること（件数はアプリによって変わります）。

   ```
   出力: C:\work\dify\<アプリ名>_仕様書.xlsx
     [OK] ノード（ID・名称）: ...
     [OK] 接続（前のノード）: ...
     [OK] 接続（次のノード）: ...
     [OK] プロンプト全文: ...
     [OK] 設定値（キー単位）: ...
   確認事項: 7件
   ```

2. Excelに次の5シートがあること：**フロー図、ノード一覧、ノード詳細、プロンプト、確認事項**
3. フロー図の日本語が文字化けしていないこと。

## 7. うまくいかないとき

| 症状 | 対処 |
|---|---|
| `py` も `python` も見つからない、またはMicrosoft Storeが開く | Pythonを再インストールし、PATHの設定を確認 |
| pipが接続エラーになる | 社内プロキシの可能性あり。`py -m pip install -r requirements.txt --proxy http://サーバー:ポート` を実行 |
| pipで権限エラーになる | `py -m pip install --user -r requirements.txt` を実行 |
| `No module named 'yaml'` など | 手順4を再実行。インストールと実行で同じコマンド（`py` または `python`）を使っているか確認 |
| 「読み込みに失敗しました」と出る | `app.yaml` の配置場所と内容を確認 |
| 「既に存在します」と出る | 上書きしてよければ `--force` を付ける |
| 実行時に `PermissionError` | 出力先のExcelを閉じて再実行 |
| 日本語フォントが見つからない | `dify_spec\diagram.py` の `FONTS` に、PCにある日本語フォントのパスを追加 |
| `[NG]` が表示される | YAMLとExcelの内容が不一致。表示された項目を確認 |

# Macで実行する場合

    uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt   # 初回のみ
    .venv/bin/python generate_spec.py            # 生成
    .venv/bin/python generate_spec.py --force    # 上書きして再生成

# 補足

- 生成後にYAMLとの照合を行い、不一致があれば終了コード1を返します。
- ノード種別の追加は `dify_spec/model.py` の `FORMATTERS` に関数を登録します。
