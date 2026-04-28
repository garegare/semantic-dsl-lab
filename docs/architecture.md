# Architecture

## 全体アーキテクチャ

このリポジトリは、自然文を段階的に構造化して `Rule(AST)` に落とす抽出パイプラインと、実文から draft resource を起こす bootstrap パイプラインを持つ。

役割は大きく分けて次の通り。

- `DocumentBlock` 層で文書を正規化する
- `Fragment` 層で分割と文脈付けを行う
- `CandidateGraph` 層で辞書一致と特徴量を集約する
- `AST` 層で `WHEN / EVENT / STATE / COUNT / CONSECUTIVE / EXCEPT / TARGET / SHALL / MAY / MUST_NOT / SHOULD / UPDATE / SET / CLEAR` の正準構造に変換する
- `Rule` / `Link` 層で保存と追跡を可能にする
- `Review` / `fallback` 層で人間確認へ流す
- `ResourceBootstrap` 層で concept / result / template / profile の draft 候補を作る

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
→ QueuePolicyService / QueuePlannerService / LlmAssistPayloadService
→ ExtractionResult
```

現行実装では `ExtractionPipeline.extract()` が orchestration を担当し、各段階の具体処理は service に分離している。

bootstrap 側は `ResourceBootstrapPipeline.bootstrap()` が担当し、既存 resource を参照しながら draft candidate と review item だけを返す。approved resource は更新しない。

bootstrap 後の評価は次の段階に分ける。

```text
source_text
→ ResourceBootstrapPipeline
→ bootstrap draft JSON
→ BootstrapDraftCompiler
→ temporary merged resources
→ ExtractionPipeline
→ before / after comparison
→ 人間確認後に approved resource 反映
```

## 主要コンポーネント責務

- `DocumentParserService`: 文章を `DocumentBlock` 群へ分解する
- `DocumentValidationService`: block 構造の欠落や不整合を検出する
- `FragmentService`: `base_profile` と `document_profile` から `RawFragment` / `AnalysisFragment` を作る
- `ConceptCandidateExtractor`: 辞書未収載の概念候補を集約する
  `resources/bootstrap/seeds/*.json` の seed を注入して動かし、語彙追加を Python コード変更から切り離す
- `ResultCandidateExtractor`: result 辞書未収載の outcome 候補を集約する
- `TemplateCandidateExtractor`: AST 化しにくい表現から template 候補を起こす
- `ProfileCandidateExtractor`: document_profile に追加検討する rule 候補を起こす
- `BootstrapReviewService`: bootstrap candidate を人間確認用 review item に変換する
- `ResourceDraftWriter`: draft candidate を `resources/bootstrap/...` 配下へ JSON 出力する
- `BootstrapDraftCompiler`: bootstrap candidate JSON と approved resource を merge し、approved resource を変更せず temporary resource を生成する
- `BootstrapSeedRepository`: bootstrap 用 seed JSON を読み込む
- `DraftEvaluationService`: approved resource と temporary resource で `ExtractionPipeline` を再実行し、Rule / fallback / review 件数を比較する
- `FragmentValidationService`: AST 前段として十分か、どの文脈が足りないかを判定する
- `ParseService`: 形態素解析・係り受け解析の結果を扱う
- `CandidateGraphService`: 候補ノード、edge、slot、signal を集約する
- `CandidateGraphService`: 候補ノード、edge、slot、signal を集約する。table では `table_header` に加えて `column_header` / `row_header` / `table_row_context` / `table_cell_context` を将来拡張用の文脈として保持する
- `TemplateMatchService`: 既知テンプレートとの照合を行う
- `TemplateMatchService`: 既知テンプレートとの照合を行う。`T009` は表意味解析の暫定 template として扱い、MVP では review 前提で使う
- `AstBuilderService`: template binding から AST ノードを安定生成し、未解決 slot を `unresolved` として返す
- `ConfidenceService`: confidence と breakdown を算出する
- `RuleService`: AST を `Rule` として確定し、`source_refs` / `confidence` / `unresolved` / `stage1_link_ids` を保持する
- `DslRendererService`: AST から DSL を生成する
- `RegenerationService`: AST から確認用自然文を再生成する
- `ReviewService`: 人間確認用の `ReviewItem` を組み立てる
- `TraceService`: 処理根拠を `ParseTrace` にまとめる
- `LinkService`: `Rule` から外部 `Link` を生成する
- `ProfileImprovementService`: review / validation から profile 改善候補を集約する
- `QueuePolicyService`: `error_label` / queue reason から handling policy を引く
- `QueuePlannerService`: `fallback_queue` / `review_queue` を `QueueHandlingPlan` に変換する
- `LlmAssistPayloadService`: `llm_allowed=true` の plan だけを局所 payload に変換する

## 実装分割

抽出と bootstrap は役割を分ける。

- `ExtractionPipeline`: 既存 resource を前提に `AST / Rule / Link / Review / QueueHandlingPlan` を作る
- `ResourceBootstrapPipeline`: 実文を前提に `concept / result / template / profile` の draft candidate と `BootstrapReviewItem` を作る
  concept 候補は `concept_seed_path` で渡した seed JSON から起こす
- `BootstrapDraftCompiler`: `concept_candidates.json` / `result_candidates.json` / `template_candidates.json` / `profile_rule_candidates.json` を temporary resource へ compile する
- `DraftEvaluationService`: `compile-draft` 後の temporary resource を使って extract の before / after を比較する

## 補足

- `ExtractionResult.queue_handling_plans` は queue item ごとの次処理方針を表す。
- `QueueHandlingPlan` を通さずに queue item を直接 LLM に投げない。
- `LlmAssistPayloadService` は対象 fragment と前後 1 件ずつの局所文脈だけを扱う。
- bootstrap candidate は人間承認前提で扱い、approved concept / template / profile を直接更新しない。
- `include-candidates` は検証用途に限る。candidate status を temporary resource に混ぜても approved resource へ反映した扱いにしない。
- generated temporary resource は approved resource と区別し、`concepts.merged.json` / `results.merged.json` / `templates.merged.json` / `document_profile.merged.json` として別ディレクトリへ出力する。
- bootstrap seed は `resources/bootstrap/seeds/` 配下の JSON で管理し、domain 追加時はまず seed を追加する。
- `T009` は「表セル由来の条件 + 義務」の暫定 template であり、`table_header` だけで表全体の意味を確定しない。抽出できても `review_queue` に流す前提で扱う。
- `SET / CLEAR` は予約ノードとして維持する。default template はまだこれらを emit しないが、DSL / 再生成 / Link では将来利用に備えた下流対応を入れている。

Python 実装のモジュール分割やディレクトリ構成は [python-architecture.md](python-architecture.md) に分けてある。
