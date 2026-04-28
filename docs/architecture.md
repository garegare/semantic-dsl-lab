# Architecture

## 全体アーキテクチャ

このリポジトリは、自然文を段階的に構造化して `Rule(AST)` に落とす抽出パイプラインを中心にしている。

役割は大きく分けて次の通り。

- `DocumentBlock` 層で文書を正規化する
- `Fragment` 層で分割と文脈付けを行う
- `CandidateGraph` 層で辞書一致と特徴量を集約する
- `AST` 層で `WHEN / EVENT / STATE / COUNT / CONSECUTIVE / EXCEPT / TARGET / SHALL / MAY / MUST_NOT / SHOULD / UPDATE / SET / CLEAR` の正準構造に変換する
- `Rule` / `Link` 層で保存と追跡を可能にする
- `Review` / `fallback` 層で人間確認へ流す

## 処理フロー

```text
source_text
→ DocumentParser
→ DocumentValidation
→ FragmentService
→ FragmentValidation
→ ParseService
→ CandidateGraphService
→ TemplateMatchService
→ AstBuilderService
→ ConfidenceService
→ RuleService
→ DslRendererService / RegenerationService
→ TraceService / LinkService / ReviewService
→ ExtractionResult
```

現行実装では `ExtractionPipeline.extract()` が orchestration を担当し、各段階の具体処理は service に分離している。

## 主要コンポーネント責務

- `DocumentParserService`: 文章を `DocumentBlock` 群へ分解する
- `DocumentValidationService`: block 構造の欠落や不整合を検出する
- `FragmentService`: `base_profile` と `document_profile` から `RawFragment` / `AnalysisFragment` を作る
- `FragmentValidationService`: AST 前段として十分か、どの文脈が足りないかを判定する
- `ParseService`: 形態素解析・係り受け解析の結果を扱う
- `CandidateGraphService`: 候補ノード、edge、slot、signal を集約する
- `TemplateMatchService`: 既知テンプレートとの照合を行う
- `AstBuilderService`: template binding から AST ノードを安定生成し、未解決 slot を `unresolved` として返す
- `ConfidenceService`: confidence と breakdown を算出する
- `RuleService`: AST を `Rule` として確定し、`source_refs` / `confidence` / `unresolved` / `stage1_link_ids` を保持する
- `DslRendererService`: AST から DSL を生成する
- `RegenerationService`: AST から確認用自然文を再生成する
- `ReviewService`: 人間確認用の `ReviewItem` を組み立てる
- `TraceService`: 処理根拠を `ParseTrace` にまとめる
- `LinkService`: `Rule` から外部 `Link` を生成する
- `ProfileImprovementService`: review / validation から profile 改善候補を集約する

## 実装分割

Python 実装のモジュール分割やディレクトリ構成は [python-architecture.md](python-architecture.md) に分けてある。
