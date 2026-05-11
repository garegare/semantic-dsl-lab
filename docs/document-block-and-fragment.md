# DocumentBlock and Fragment

## Ingestion

`DocumentBlock` の前段には、入力形式依存の抽出層を置けるようにする。

- `SourceArtifact`: `markdown` / `docx` / `xlsx` / `pptx` / `pdf` / `image` などの入力 artifact
- `ExtractedDocument`: 入力依存の抽出結果
- `ExtractedElement`: paragraph、heading、table、textbox、diagram node などの抽出要素

この層では、元ファイル位置や抽出手法、confidence など、入力形式ごとの traceability を厚く保持する。

`docx` では、最初から Markdown 文字列へ変換し切るのではなく、OOXML の paragraph / list / table を `ExtractedElement` として取り出し、その後 `DocumentBlock` へ正規化する。
変更履歴は `docx_revision_mode=final|original` で抽出モードを切り替え、挿入/削除の痕跡は metadata に残す。
list は `numId` / `ilvl` を使って nested parentage を保持し、table header は `tblHeader` と内容 heuristic の両方で判定する。

外部 pipeline が出力した structured JSON を使う場合は、`ExternalDocumentPayload` / `ExternalDocumentSegment` を `ExternalDocumentAdapter` で `DocumentParseResult` へ変換する。
この経路は parser 本体の special case ではなく、parser の手前に置く独立 adapter 層として扱う。

## DocumentBlock

`DocumentBlock` は、入力文書を見出し・段落・表・箇条書きなどに正規化した構造単位。

`DocumentBlock` 自体は入力依存の中間表現ではなく、下流本体が前提にする canonical 表現である。

実装上は `DocumentParserService` が `SourceArtifact -> ExtractedDocument -> DocumentParseResult` を扱えるようにし、`DocumentValidationService` が block 単位の妥当性を検査する。

`DocumentBlock` には次の trace bridge を保持する。

- `source_artifact_id`: 元 artifact 参照
- `source_element_ids`: どの extracted element 由来か

これにより `Rule -> Fragment -> DocumentBlock -> ExtractedElement -> SourceArtifact` を後から辿れる。

external adapter 経路では `source_element_ids` に upstream `segment_id` を保持し、page / sheet / row / column / cell などの位置情報は `DocumentBlock.metadata` に文字列化して残す。
`heading_path` や `parent_block_id` も adapter 側で canonical 化してから下流へ渡す。

## Fragment

`Fragment` は、AST 生成前の分割結果であると同時に、仕様知識ノードの元になる基底モデル。

- `RawFragment`: 元文に忠実な最小分割単位
- `AnalysisFragment`: AST 生成に使う、文脈付きの意味単位

`RawFragment` は span、適用 profile、split decision を保持する。`AnalysisFragment` は raw fragment 群と前後文脈を束ねる。

extract 後段では `AnalysisFragment` ごとに `SpecKnowledgeNode` を組み立てる。

- `rule`: AST を持つ仕様ルール
- `glossary`: 用語定義
- `rationale`: 背景・理由
- `unresolved`: 未確定事項
- そのほかは `unknown` を起点に拡張する

これにより、AST 化できる fragment だけでなく、語彙集や理由説明のような AST 非対象 fragment も捨てずに index 化する。

fragment service では、条件節の末尾だけでなく、`ただし` / `なお` / `一方` / 除外句 / 長い読点連鎖の手前でも raw 境界を作れるようにする。analysis ではそれらをそのまま 1 文 1 fragment に再結合せず、条件節は直後の本体とまとめつつ、例外句や補足句は独立した `AnalysisFragment` にして downstream の candidate extraction に渡す。

external adapter は downstream compatibility のために raw / analysis fragment の初期形も出力できる。adapter 産物を使って extract する場合は、その fragment を `ExtractionPipeline.extract_from_adapted_document()` にそのまま渡し、artifact 観察結果と実際の抽出入力を一致させる。
一方で `extract_from_document_parse_result()` は fragment 再生成ルートなので、phase 比較ではなく block 互換性確認に使う。
`extract_from_canonical_inputs()` は両者の中間で、adapter に限らず canonical block/fragment artifact をすでに持つ呼び出し元が使う共通入口とする。

## FragmentValidation

`FragmentValidationReport` は `analysis_fragment` ごとの検証結果。

主な見方は次の通り。

- `needs_context`: 前後文脈が足りない
- `blocking_issues`: AST 化を止める
- `warning_issues`: review に出すべき注意点
- `suggestions`: profile や split ルール改善の候補

`FragmentValidationService` は、条件節の未分割、照応、例外範囲、表ヘッダ、ネスト list などを見て判定する。

## fallback_queue / review_queue

`ExtractionPipeline` は、検証と AST 生成の結果に応じて次の 2 つの導線を返す。

- `fallback_queue`: まだ AST に落とせない断片
- `review_queue`: AST はできたが人間確認が必要な断片

この 2 つは、文書全体を LLM に投げるためのものではない。断片単位で局所的に扱い、必要な範囲だけ追加確認するための導線として使う。
