# zizのマジックコマンドとVS Codeスニペット

**ziz 個人環境** または **案件用のzizカーネル**を選ぶと、マジックコマンドを使えます。スニペットを使う場合は、Pythonセルで `zz_` と入力して候補を選びます。引数の入力位置は `Tab` で移動できます。入力を終えたらセルを実行します。

## スニペットを登録する

[初回セットアップの⑤](../初回セットアップ.html)で [zizai-notebook.code-snippets](zizai-notebook.code-snippets) を登録します。

## コマンドと入力例

### 選択できる引数

| コネクタ | 引数 | 登録時の3候補 |
| --- | --- | --- |
| BigQuery | プロジェクトID | `project-id-1`、`project-id-2`、`project-id-3` |
| BigQuery | データセットID（`zz_bq_table`） | `dataset_1`、`dataset_2`、`dataset_3` |
| DuckDB | 接続先DBファイル | `集計.duckdb`、`検証.duckdb`、`分析.duckdb` |
| GCS | バケット名 | `bucket-1`、`bucket-2`、`bucket-3` |
| Vector | コレクション名（`zz_vec`） | `社内FAQ`、`商品情報`、`操作手順` |
| Vector | DBファイル（`zz_vec_file`） | `社内FAQ.vector.duckdb`、`商品情報.vector.duckdb`、`操作手順.vector.duckdb` |

候補は例です。入力するたびに使うIDやパスの候補は、登録した [スニペット設定](zizai-notebook.code-snippets) で書き換えられます。SQLファイル、転送ファイル、オブジェクト名、検索文は候補を選んだ後に入力します。

### フォーム・案件設定・書き出し

| 入力する短縮名 | セルに入るコマンド | 引数 |
| --- | --- | --- |
| `zz_form` | `%ziz_form` | 共通フォームを開き、画面でコネクタを選択。`%form` も使用可能 |
| `zz_form_yaml` | `%ziz_form "forms.yaml"` | フォーム定義ファイルのパス。相対パスはカーネルの作業フォルダ基準 |
| `zz_init` | `%ziz init` | 案件フォルダを画面で指定 |
| `zz_setup` | `%ziz setup` | 案件フォルダと利用するコネクタ・実行環境を画面で指定 |
| `zz_env` | `%ziz env create` | 案件専用環境の対象フォルダを画面で指定 |
| `zz_export` | `%export` | 引数なし。保存済みNotebookと同じ場所に同名の `.py` を作成 |

### BigQuery・DuckDB

| 目的 | BigQuery | DuckDB |
| --- | --- | --- |
| セルに直接書いたSQLを実行 | `zz_bq_sql` → `%%bq` | `zz_duck_sql` → `%%duck` |
| SQLファイルを1件実行 | `zz_bq_file` → `%bq` | `zz_duck_file` → `%duck` |
| SQLファイルを複数実行 | `zz_bq_files` → `%bq` | `zz_duck_files` → `%duck` |
| プロジェクト・データセットを選び、テーブルを参照 | `zz_bq_table` → `%%bq` | — |

`zz_bq_table` では、プロジェクト、データセット、テーブル名の順に指定します。選んだプロジェクトIDは `--project-id` とSQL内のテーブル参照の両方に入ります。

| 引数 | 入力パターン |
| --- | --- |
| BigQueryの接続先 | `--project-id "project-id"` または `--project-id $project_id`。省略時は `zizai_bq_project` を参照 |
| DuckDBの接続先 | `--db-file "集計.duckdb"` または `--db-file $db_file`。省略時は `zizai_duck_db` を参照 |
| SQLファイル | `"売上.sql"` または `$sql_file`。複数の場合は空白で区切る。`--sql-file "売上.sql"` のように指定することも可能 |
| SQLへの値の差し込み | 固定値は `--param:year="2026"`、Python変数は `--param:year=$year`。どちらも文字列としてSQLの `{year}` に差し込む。`"$year"` は文字列の `$year` |
| 同時実行数 | 複数のSQLファイルに `--max-threads 3`。省略時は最大3件。順番に実行する場合は `--max-threads 1` |
| 結果の出力先 | 省略でセルに表示。`> df` でPython変数に代入。`> "結果.csv"`・`> "結果.xlsx"`・`> $output_path` でファイル保存。複数ファイルの結果はファイルパスをキーとする辞書 |

SQL本文はセルマジックの2行目から書きます。複数SQLファイルの結果は表示するか、`> results` のように変数へ代入します。

```sql
%%bq --project-id $project_id --param:year=$year > df
SELECT {year} AS year
```

```text
%duck --db-file "集計.duckdb" $sales_sql "在庫.sql" --max-threads 2 > results
```

### GCS・ベクトル検索

| 入力する短縮名 | セルに入る例 | 引数 |
| --- | --- | --- |
| `zz_gcs_upload` | `%gcs "gs://bucket-1/report.csv" < "送信.csv"` | GCSのURIとローカルファイル。パス変数は `< $file_path` |
| `zz_gcs_download` | `%gcs "gs://bucket-1/report.csv" > "受信.csv"` | GCSのURIと保存するファイル名。パス変数は `> $output_path` |
| `zz_vec` | `%%vec 社内FAQ` | コレクション名。検索文は2行目から |
| `zz_vec_file` | `%%vec "社内FAQ.vector.duckdb"` | DBファイルのパス。末尾にコレクション名を指定する場合は、DBのファイル名に対応するコレクション名を使う |

ベクトル検索は複数行を1件の検索文として扱い、上位5件を表示します。

```text
%%vec "社内FAQ.vector.duckdb" 社内FAQ
商品の返品方法は？
返送料は誰が負担しますか？
```
