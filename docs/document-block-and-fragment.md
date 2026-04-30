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

## DocumentBlock

`DocumentBlock` は、入力文書を見出し・段落・表・箇条書きなどに正規化した構造単位。

`DocumentBlock` 自体は入力依存の中間表現ではなく、下流本体が前提にする canonical 表現である。

実装上は `DocumentParserService` が `SourceArtifact -> ExtractedDocument -> DocumentParseResult` を扱えるようにし、`DocumentValidationService` が block 単位の妥当性を検査する。

`DocumentBlock` には次の trace bridge を保持する。

- `source_artifact_id`: 元 artifact 参照
- `source_element_ids`: どの extracted element 由来か

これにより `Rule -> Fragment -> DocumentBlock -> ExtractedElement -> SourceArtifact` を後から辿れる。

## Fragment

`Fragment` は、AST 生成前の分割結果を表す基底モデル。

- `RawFragment`: 元文に忠実な最小分割単位
- `AnalysisFragment`: AST 生成に使う、文脈付きの意味単位

`RawFragment` は span、適用 profile、split decision を保持する。`AnalysisFragment` は raw fragment 群と前後文脈を束ねる。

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
