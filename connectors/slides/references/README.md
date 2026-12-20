# スライドコネクタの参照資料

- エンジンは Zizai Slides v0.6.1 の [zizai_slides/](https://github.com/tomohiro-ono-works/marp-css-design/tree/d94749304af74fc0bf084079c17d19fe8bdcba01/zizai-slide-studio/zizai_slides) を同梱しています。取り込み元のコミットは `d94749304af74fc0bf084079c17d19fe8bdcba01` です。
- [MITライセンス](LICENSE) を添付しています。
- エンジンと組み込みCSSの正本は上流にあります。版を更新するときは `zizai_slides/` をまとめて取り込み、直接入力、ファイル指定、CSS適用を確認します。
- 図・表の埋め込みは [Zizai Diagrams v0.7.0](https://github.com/tomohiro-ono-works/marp-css-design/tree/1517d94cdba45b6acab52466f00b2eaf2b7290a6/zizai-diagrams) の `slide_bridge` を使います。図示エンジンとアイコンは、Notebookと同じPython環境に導入した上流パッケージから読み込みます。 [上流のアイコン出典](https://github.com/tomohiro-ono-works/marp-css-design/blob/1517d94cdba45b6acab52466f00b2eaf2b7290a6/zizai-diagrams/zizai_diagrams/assets/icons/SOURCES.md)
- 自作CSSのひな形は [config/custom.example.css](../config/custom.example.css) にあります。
