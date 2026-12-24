# チーム共通の既定値と参照ファイル

保存したNotebookからフォームを開くと、案件ワークスペース、zizのインストール先、インストール先の `team-defaults/` の順に設定を参照します。個人環境のカーネルでも案件の設定を使えます。

チームで共用する設定やファイルをこのフォルダに置きます。案件ごとのコネクタや実行環境は、作業用Notebookで `%ziz setup` を実行して選びます。

| 配置 | 利用される場所 |
| --- | --- |
| `.ziz/config/slides.css` | スライドの「MarkdownをPPTXに変換」のCSS初期値 |
| `references/RENAME.csv` | データ統合の「RENAMEリストで列名変更」の初期値 |
| `.ziz/config/<コネクタ名>.json` | コネクタごとの既定値 |

たとえば、次を `.ziz/config/csv.json` に保存すると、CSVの読み込みフォームで区切り文字にパイプが入ります。

```json
{
  "actions": {
    "import": {"delimiter": "|"}
  }
}
```

ファイル型の項目では、`config/ファイル名` で `.ziz/config/` 内のファイルを、`references/ファイル名` で参照ファイルを指定できます。旧形式の `config/form-defaults.json` も読み込めます。フォーム上で入力した値は、そのフォームの操作中は既定値より優先されます。ベクトルDBの既定の置き場所は案件の `vector-db/` です。
