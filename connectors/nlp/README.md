# NLP

セットアップNotebookで `nlp` を選ぶと、依存ライブラリの導入とコネクタの登録ができます。`%form` の「NLP」から、正規化・自然言語解析・キーワード重要度分析を選べます。

```python
from nlp_connector import analyze_text, analyze_keyword_importance

text = '売上を分析してください。'
result = analyze_text(text)
keywords = analyze_keyword_importance(text, method='textrank')
```

全アクションは `str` または DataFrame を受け取り、DataFrame を返します。文字位置は原文の0始まりで、終了位置は範囲に含みません。TF-IDFには、複数の入力文書または参照文書の `corpus` が必要です。既定の共参照解析は、先行する人物名と明示的な代名詞に対応する簡易ルールです。別の共参照処理を使う場合は、`resolver` に関数を指定できます。

KeyBERTは取得済みの埋め込みモデルを読み込みます。既定モデルは `cl-nagoya/ruri-v3-130m` の固定版です。まだ取得していない場合は、同じNotebook環境で次のセルを一度実行してください。`embedding_model` にはローカルのSentence Transformerモデルのフォルダも指定できます。

```python
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id='cl-nagoya/ruri-v3-130m',
    revision='e3114c6ee10dbab8b4b235fbc6dcf9dd4d5ac1a6',
)
```
