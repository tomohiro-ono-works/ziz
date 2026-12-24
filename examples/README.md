# コネクタ別デモ

[個人環境のセットアップ](../setup/setup-ziz.ipynb)を済ませ、案件Notebookの `%ziz setup` で試すコネクタを選びます。各デモを開き、設定したzizカーネルで上から実行します。

| コネクタ | デモで試すこと |
| --- | --- |
| [BigQuery](bigquery-demo.ipynb) | 固定値を返すSQLを実行 |
| [CSV](csv-form.ipynb) | CSVの読み込みと書き出し |
| [データ統合](dataintegration-demo.ipynb) | 店舗ごとの売上累計 |
| [DuckDB](duckdb-demo.ipynb) | 一時DBの作成とSQL実行 |
| [Excel](excel-demo.ipynb) | シートへの書き出しと読み込み |
| [全文検索](fulltext_search-demo.ipynb) | FAQの登録とキーワード検索 |
| [GCS](gcs-demo.ipynb) | 指定したオブジェクトをダウンロード |
| [Knowledge](knowledge-demo.ipynb) | グラフに関係を登録して検索 |
| [機械学習](verify-machine-learning.ipynb) | モデルの比較・学習・適用 |
| [自然言語処理](nlp-demo.ipynb) | 全角文字・空白の正規化 |
| [Python](python-form.ipynb) | 一時ファイル内の `main()` を実行 |
| [Shell](shell-demo.ipynb) | BATを実行して標準出力を取得 |
| [Slack](slack-demo.ipynb) | 指定した検証用チャンネルへ送信 |
| [スライド](slides-demo.ipynb) | MarkdownからPowerPointを生成 |
| [統計分析](verify-statistics.ipynb) | 基本統計・相関・グループ比較 |
| [ベクトル検索](vector-demo.ipynb) | FAQをベクトル化して検索 |
| [Windows](windows-demo.ipynb) | Markdownファイルを作成 |

BigQuery・GCS・Slackの実行には接続先の入力が必要です。Vectorでモデルを使うデモも、Notebookの指示に沿って有効にします。
