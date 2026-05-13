# Architecture

## 全体アーキテクチャ

このリポジトリは、元文書を段階的に構造化し、候補 resource の生成・人間確認・試験用 resource 化・Rule 抽出・評価・正本反映までを一つの流れとして扱う。

基本入力は元文書のみで、既存 resource や concept seed は任意の補助入力とする。
bootstrap / extract / draft evaluation は別物ではなく、この本流を前半または後半だけ切り出した部分実行として位置付ける。

resource 解決については、`shared_resources/` 直参照を正本契約にせず fallback 専用へ寄せる。
runtime が何を読むかは `ResolvedResourceBundle`、profile 層の正準入力は `ProfileStack`、approved 反映先は `PromotionTarget` で表す。
`runtime_source` と `promotion_target` は別契約であり、同一でなくてよい。
`ResolvedResourceBundle` と `ProfileStack` は `extract` / `bootstrap` / `draft evaluation` / `analysis-session` で導入を開始した。
一方で `PromotionTarget` による write 境界分離はまだ設計契約段階であり、以下の詳細文書は implementation status を含む契約案として読む。
詳細は次を参照する。

- [resolved-resource-bundle](resolved-resource-bundle.md)
- [profile-stack](profile-stack.md)
- [promotion-target](promotion-target.md)

役割は大きく分けて次の通り。

- `DocumentBlock` 層で文書を正規化する
- `Ingestion` 層で入力 artifact を抽出表現へ変換する
- `Fragment` 層で分割と文脈付けを行う
- `FragmentDiff` 層で文書表現差分を扱う
- `Normalization` 層で concept / result / template / profile / extract をまたぐ名寄せ cluster を管理する
- `CandidateGraph` 層で辞書一致と特徴量を集約する
- `AST` 層で `WHEN / EVENT / STATE / COUNT / CONSECUTIVE / EXCEPT / TARGET / SHALL / MAY / MUST_NOT / SHOULD / UPDATE / SET / CLEAR` の正準構造に変換する
- Rule 系 AST node は `modifiers` を持てる。`medium / via / using / manner / purpose / scope / location / interface / timing` などの意味修飾句は個別フィールドへ増殖させず、`kind / value / source_text` の list で保持する
- `AstDiff` 層で意味差分を扱う
- `AST Quality` 層で coverage / gap / contradiction / unparsed fragment を診断する
- `Rule` / `Link` 層で保存と追跡を可能にする
- `Review` / `fallback` 層で人間確認へ流す
- `ResourceBootstrap` 層で concept / result / template / profile の draft 候補を作る

## FullPipeline 全体フロー

凡例は次の通り。

- ☆: 実装済み・ほぼ完成
- ★: 実装はあるが途中
- △: 未実装

```text
☆ 元文書
→ ☆ Ingestion / 抽出
  入力 artifact を `ExtractedDocument` / `ExtractedElement` へ落とす
  `docx` / `xlsx` / `pptx` / `pdf` / `image` ごとの差はここで吸収する
  `docx` はまず OOXML paragraph / list / table を structure-aware に抽出し、平文へ潰し切らず traceability を保持する
  `docx` の変更履歴は `final/original` 抽出モードを持ち、XML run 分断は extractor 側で再結合する
  外部 pipeline がすでに Word/Excel を structured JSON へ分解済みの場合は、normal text parser へ混ぜず `ExternalDocumentAdapter` で canonical input へ変換する
→ ☆ 文書構造化
  Markdown / text を見出し・段落・箇条書き・表・コードブロックなどに分ける
→ ☆ フラグメント化
  後で意味抽出しやすい小さな断片に分ける
→ ★ 語彙・表現の洗い出し
  元文書から重要そうな単語や言い回しを機械的に拾う
  実装はあるが、まだ seed 前提が強く、完全な元文書のみ抽出には未完成
→ △ AIによる候補整理
  拾った単語や言い回しを AI に整理させる
  文書全体は渡さず、候補語・短い周辺文・見出し程度だけを渡す
  queue 側の LLM payload 設計はあるが、bootstrap 語彙候補向けの LLM 整理は runner 未実装
→ ★ リソース候補の作成
  概念候補 / 結果語候補 / 文型候補 / 文書読み取りルール候補を draft として作る
  `ResourceBootstrapPipeline` は実装済みだが、語彙候補は seed 依存が残る
→ ★ 人間確認
  候補を人間が承認・修正・却下する
  `BootstrapReviewItem` はあり、`review_priority` と warning を見ながら確認できる
  承認 / 修正 / 却下の完全な反映フローはまだ継続実装中
→ ☆ 試験用リソース化
  候補を temporary resource に変換する
  `BootstrapDraftCompiler` は実装済みで、approved resource は変更しない
→ ☆ Rule抽出
  試験用 resource を使って元文書から AST / Rule / DSL / 再生成文を作る
  `ExtractionPipeline` / AST / Rule / Link / `QueueHandlingPlan` は MVP 完成
→ ☆ 評価
  before / after を比較する
  `DraftEvaluationService` で Rule 件数や fallback 件数などを比較できる
→ ★ 正本リソースへ反映
  効果があり内容も妥当な候補だけを approved resource に反映する
  `ApprovedResourceApplyService` と `apply-approved` CLI で、`status=approved` の候補だけを dry-run / 明示 write で反映できる
  generated/document profile の term diff は `promote-profile-terms` で domain profile へ昇格できる
  candidate の自動 approved 化や自動採用はしない
```

## 部分実行の位置付け

- `FullPipeline`: 元文書から候補生成・人間確認・試験用 resource 化・Rule 抽出・評価・正本反映まで通す本流
- `Bootstrap`: `FullPipeline` の前半だけを実行する部分実行。語彙 / 文型 / profile 候補を作る
- `Extract`: 既存 resource を使って Rule 抽出だけを行う部分実行。`FullPipeline` の後半だけを切り出したもの
- `Draft Evaluation`: 候補 resource を試験的に使い、extract の改善効果を見る部分実行
- `Concept seed`: 任意の補助入力。必須ではなく、将来的には元文書だけから語彙候補を抽出できるようにする

## 処理フロー

```text
source_text
→ SourceArtifact / ExtractedDocument
→ DocumentParser
外部 structured JSON
→ ExternalDocumentAdapter
→ DocumentParseResult
→ DocumentValidation
→ FragmentService
→ DocumentDiffPipeline では `fragment_key` / `source_fingerprint` で旧新 Fragment を照合
→ FragmentValidation
→ ParseService
→ CandidateGraphService
→ TemplateMatchService
  `required_bindings` に加えて optional modifier binding も返す
→ AstBuilderService
  Rule 系 node の `modifiers` を組み立てる
→ DocumentDiffPipeline では `ast_key` で旧新 AST を照合
→ AstQualityAnalyzer
  AST coverage / matrix / gap / consistency / unparsed report を生成する
→ ConfidenceService
→ RuleService
→ DslRendererService / RegenerationService
→ TraceService / LinkService / ReviewService
→ QueuePolicyService / QueuePlannerService / LlmAssistPayloadService
→ ExtractionResult
```

現行実装では `ExtractionPipeline.extract()` が orchestration を担当し、各段階の具体処理は service に分離している。

bootstrap 側は `ResourceBootstrapPipeline.bootstrap()` が担当し、元文書を起点に必要に応じて既存 resource や seed を補助入力として参照しながら draft candidate と review item だけを返す。approved resource は更新しない。

`FullPipeline` を部分実行へ切り出すと、現在の orchestration は次のように対応する。

```text
Bootstrap
source_text
→ ResourceBootstrapPipeline
→ bootstrap draft JSON

Draft Evaluation
bootstrap draft JSON
→ BootstrapDraftCompiler
→ temporary merged resources
→ ExtractionPipeline
→ before / after comparison

Extract
source_text
→ ExtractionPipeline
→ AST / Rule / Link / Review / QueueHandlingPlan
```

AI候補整理の前段は次の JSON フローで扱う。

```text
bootstrap candidates
→ candidate similarity groups
→ AI review input
→ LLM
→ AI candidate suggestions
→ human review
→ approved resource reflection
```

- `AICandidateReviewInput` は similarity group 単位を基本に、小さな候補集合だけを LLM へ渡す
- `AICandidateSuggestion` / `AICandidateSuggestionBatch` は AI整理案であり、正本 resource ではない
- AI整理案は必ず schema validation し、そのまま信用しない
- AI候補整理 prompt は `prompts/ai_candidate_review_prompt.md` を正本テンプレートとし、JSON only 出力を強制する
- 人間確認ではスキーマ自体は変えず、`status` と必要 field を更新する
- `approved` / `edited` になった suggestion だけが後段反映の対象になる
- `representative_concept_id` は将来の正本 `Concept.concept_id` 候補として必須にする
- LLM が `approved` を返しても自動承認とは見なさず、`needs_review` として扱う

Concept Registry を使う flow は次のように分離する。

```text
approved / edited suggestion
→ RegistryPatchGeneratorService
→ RegistryPatch
→ ConceptRegistryService.validate_patches
→ ConceptRegistryService.apply_patches
→ ConceptRegistry 更新
→ ConceptRegistryResolver
→ ExtractionPipeline で approved concept_id を優先
```

- `shared_resources/concept_registries/` は承認済み concept の正本を置く
- `shared_resources/registry_patches/` は review 後 suggestion から作る patch を置く
- AI suggestion や candidate は registry を直接更新しない
- `ConceptRegistryResolver` は alias / canonical / concept_id を使って既存 concept へ寄せる
- `not_alias` / `merge_block` に反する suggestion は resolver で document-local fallback へ倒す
- 解決できない candidate は document-local concept として downstream に残す

## 主要コンポーネント責務

- `DocumentParserService`: 文章を `DocumentBlock` 群へ分解する
- `SourceArtifact`: 取り込み対象の元 artifact を表す。format、path、checksum、revision を保持する
- `ExtractedDocument` / `ExtractedElement`: 入力形式依存の抽出結果。paragraph / table / textbox / diagram node などを持ち、traceability を厚く保持する
- `DocumentParserService`: `SourceArtifact -> ExtractedDocument -> DocumentBlock` の正規化境界を担当する
  format ごとの route registry を持ち、`markdown` / `plain_text` / `docx` などを extractor + canonicalizer の組で差し替え可能にする
- `DocumentValidationService`: block 構造の欠落や不整合を検出する
- `FragmentService`: `base_profile` と effective profile から `RawFragment` / `AnalysisFragment` を作る
  effective profile は `base -> domain -> document/generated` の継承を `EffectiveProfileService` で解決してから使う
  engine default の clause split heuristic は `ClauseSplitRuleSet` resource から読み、文書固有の追加調整だけを profile で扱う
  `fragment_id` は downstream 参照用 ID としつつ、`content_key` / `location_key` / `fragment_key` / `source_fingerprint` を同時に付与する
  `fragment_revision` / `lineage_id` / `previous_fragment_revision` / `previous_source_fingerprint` / `diff_status` を持てるようにし、差分解析では lineage を継承する
  `fragment_key` は再照合用、`source_fingerprint` は本文完全一致判定用で、章移動だけでは変わらない
- `ConceptCandidateExtractor`: 辞書未収載の概念候補を集約する
  engine default の stopword / warning / relation heuristic は `CandidateExtractionPolicy` resource から読み、profile term はその後段の文書固有調整に限定する
  見出し語、複合名詞 chunk、shallow role、warning を evidence ごとに集約し、`review_priority` を付ける
  `Xに Yする` / `Xは対象外` / `Xから Yする` / `Xへ Yする` / `Xとして Yする` のような助詞パターンも shallow role として拾う
  heading 由来の長い節タイトル候補は evidence を保持したまま低優先化し、弱い単独文脈語も複合候補を残したまま低優先化する
  effective profile の `context_terms` / `suppressed_terms` / `manual_terms` も warning と priority cap に反映し、AI review 前の bootstrap 段階から generic/context 候補を弱める
  candidate similarity 前段の前処理として部分候補へ `parent_candidate_id` / `candidate_relation` を付け、削除せず review へ流す
- `ResultCandidateExtractor`: result 辞書未収載の outcome 候補を集約する
- `NormalizationRepository` / `NormalizationService`: `shared_shared_resources/normalization/*.json` の cluster resource を読み込み、concept / result / template / profile / extract で共通の canonical / alias / action-result bridge を引く
- `ParseService`: heuristic parser engine。token / shallow role の既定 heuristic は `HeuristicRuleSet`、predicate surface normalize は normalization surface rule、particle-based shallow role pattern は role pattern resource から読む
- `TemplateCandidateExtractor`: AST 化しにくい表現から template 候補を起こす
- `ProfileCandidateExtractor`: document_profile に追加検討する rule 候補を起こす
- `CandidateSimilarityService`: seed なし bootstrap で分散した concept candidate に対して、正規化一致・部分包含・構成語一致・role 一致・evidence 近接から `CandidateSimilarity` / `CandidateSimilarityGroup` を作る。自動統合はせず、AI補助と人間確認の前段整理だけを担当する
  score weight / threshold / suffix / generic surface は `SimilarityPolicy` resource に置き、service 本体へ固定値を追加しない
- `SpecKnowledgeIndexService`: `AnalysisFragment` / `Rule` / `Link` から `SpecKnowledgeNode` を組み立てる
  glossary / rationale / unresolved の既定分類語や regex は `SpecKnowledgePolicy` resource から読み、文書固有の追加調整だけを profile 側へ寄せる
  glossary の subject 解決は完全一致だけで確定させず、正規化一致・alias 一致・部分一致候補を `subject_candidates` と `needs_review` へ落とせるようにする
  rationale 不足診断は policy で有効化し、`rule` / `target_group` / `section_group` 単位の粒度を切り替えられるようにする
- `AICandidateReviewInputBuilder`: `ConceptCandidate` / `BootstrapReviewItem` / `CandidateSimilarity` / `CandidateSimilarityGroup` から LLM 向けの `AICandidateReviewInput` を作る。warning は `warning_label` に圧縮し、evidence は短く切って渡す。さらに `queue_type=merge/split/context/manual` を付けて、同義 merge、粒度差 split、文脈語、曖昧候補を事前分離する。mixed batch は candidate 間 graph を分解し、hub/generic node や weak context/subspan leaf を component 接続に使わず、core component だけを split/merge queue に残す
- `AICandidateSplitSuggestionCompiler`: `split` queue を LLM に投げず、representative + separate を deterministic compile する。動詞活用形や抽出ミスは `ai_suppressed_items.json`、文脈語は `ai_context_review_items.json`、vendor/product conflict は `ai_product_conflict_items.json`、本当に曖昧なものだけ `ai_manual_review_items.json` へ送る
- `BootstrapReviewService`: bootstrap candidate を人間確認用 review item に変換する
- `analysis-session` CLI: `sessions/<session-id>/` 配下へ `session.json` / `decisions.json` / `history.log` / `artifacts/` を持つ review session を作り、startup で session 一覧、新規作成、resume / inspect / rebuild / delete を扱う。review 画面は fixed header / fixed field name / one-character command の安定出力を維持する。decision の永続キーは `local_concept_id` を優先し、未設定時だけ `candidate_id` を fallback とする。`source_text_preview_split` は source text を review 表示用に簡易分割したものであり、`ParseService.tokens` そのものではない。session config は path 個別保存ではなく `ResolvedResourceBundle` と `input_overrides` を保持する。ここでの `input_overrides` は永続監査ログではなく、「その session 起動で明示された CLI override の snapshot」である。rebuild は保存済み bundle を基本にしつつ、session 再開時に明示された CLI override だけを再適用する
- `AICandidateSuggestionValidator`: LLM 出力 JSON を `AICandidateSuggestionBatch` として検証し、未知 `source_candidate_ids`、空の `representative_concept_id`、不正 JSON、`approved` status の丸めを扱う
- `ApprovedResourceApplyService`: `status=approved` の candidate だけを正本 resource へ反映する。既存 ID は上書きせず、dry-run を既定にする
- `ConceptRegistryRepository`: `ConceptRegistry` JSON の load/save を担う
- `RegistryPatchGeneratorService`: approved / edited suggestion を `RegistryPatch` に変換する
- `ConceptRegistryService`: patch validate / apply と registry 整合性検証を担う
- `ConceptRegistryResolver`: `ConceptCandidate` や `CandidateGraph.resolved_slots` を approved concept_id へ寄せる
- `ExtractionPipeline`: registry 解決済み slot を使い、deprecated concept が AST に残った場合は review warning として流す
- `AstQualityAnalyzer`: `Rule` / `AnalysisFragment` / `QueueItem` / `ConceptRegistry` / `EffectiveProfile` を読み、`ast_quality_report.json` と派生 JSON を生成する。診断は rule-based に留め、仕様の正誤や resource 正本更新を自動決定しない
- `ImprovementReviewBuilderService`: finding / spec knowledge suggestion を `ImprovementReviewItem` へ変換し、accept/reject/suppress/defer の前段 review 導線を作る
- `ImprovementPatchGeneratorService`: `ReviewDecision` から `ImprovementPatch` を生成し、反映先を `concept_registry` / `spec_knowledge` / `quality_policy` / `template` / `profile` / `issue` に分岐する
- `ImprovementPatchApplyService`: improvement patch の validate / dry-run / apply / rerun summary を担当し、既存の registry patch 運用や spec knowledge JSON を壊さずに反映する。`--history-file` を指定した apply では `ImprovementHistoryEntry` を追記し、patch 単位の outcome、review_id、created issue を file-based に監査できる。`--ast-file` / `--fragments-file` を伴う apply では apply 後に AST quality rerun を自動実行し、summary と output JSON を更新できる
- `ResourceDraftWriter`: draft candidate を `shared_shared_resources/bootstrap/...` 配下へ JSON 出力する
- `BootstrapDraftCompiler`: bootstrap candidate JSON と approved resource を merge し、approved resource を変更せず temporary resource を生成する
- `BootstrapSeedRepository`: bootstrap 用 seed JSON を読み込む
- `DraftEvaluationService`: approved resource と temporary resource で `ExtractionPipeline` を再実行し、Rule / fallback / review 件数を比較する
- `FragmentValidationService`: AST 前段として十分か、どの文脈が足りないかを判定する
- `ParseService`: 形態素解析・係り受け解析の結果を扱う。tokenizer 自体は backend ごとに切り替えるが、`chunks` / `shallow_roles` は共通後処理で組み立てる。default は heuristic backend で、`tokens` に加えて `chunks` / `shallow_roles` を返す。Sudachi backend は optional で、Sudachi tokenization 後も同じ後処理で chunk / shallow role を補完する
  base heuristic には、stopword / discourse marker / reference marker の feature 付与、chunk boundary 制御、述語正規化、code/file token 検出のような汎用仕組みだけを置く。`GitHub Actions` や `secret scanning` のような技術語の意味づけや cross-layer canonicalization は profile / normalization / resource 側へ寄せ、heuristic 本体へ過剰に固定語彙を直書きしない
- `CandidateGraphService`: 候補ノード、edge、slot、signal を集約する。table では `table_header` に加えて `column_header` / `row_header` / `table_row_context` / `table_cell_context` を将来拡張用の文脈として保持し、正規化 cluster の alias 展開と action-result bridge もここで利用する
- `TemplateMatchService`: 既知テンプレートとの照合を行う
- `TemplateMatchService`: 既知テンプレートとの照合を行う。`T009` は表意味解析の暫定 template として扱い、MVP では review 前提で使う
- `AstBuilderService`: template binding から AST ノードを安定生成し、未解決 slot を `unresolved` として返す
  root AST には `ast_id` / `ast_key` と source fragment metadata を持たせ、章移動や見出し変更だけでは `ast_key` が変わらないようにする
- `FragmentDiffService`: 旧新 Fragment を比較し、`unchanged / moved / text_changed / added / removed / possibly_same` を返す
- `FragmentLineageService`: 旧新 Fragment の照合結果から `fragment_id` を継承し、本文変更時だけ `fragment_revision` を上げる
- `AstDiffService`: 旧新 AST を比較し、`unchanged / modified / added / removed` と changed slot を返す
- `DocumentDiffPipeline`: Fragment差分とAST差分を分離して `DocumentDiffResult` にまとめる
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

`FullPipeline` 全体の中で、抽出と bootstrap は責務単位で分割している。

- `ExtractionPipeline`: 既存 resource を前提に `AST / Rule / Link / Review / QueueHandlingPlan` を作る。`FullPipeline` 後半と `Extract` 部分実行を担当する
  parser 入口だけでなく、adapter 済み `DocumentParseResult` を直接受ける `extract_from_document_parse_result()` も持つ
  adapter が `RawFragment` / `AnalysisFragment` を生成済みのときは `extract_from_adapted_document()` / `extract_from_canonical_inputs()` でそのまま流し、観察用 artifact と実際の抽出入力がずれないようにする
  使い分けは `extract_from_document_parse_result() = block のみ保持している呼び出し元向け`、`extract_from_canonical_inputs() = block と fragment をすでに保持している呼び出し元向け`、`extract_from_adapted_document() = external adapter 利用者向けの推奨入口` とする
- `ResourceBootstrapPipeline`: 実文を前提に `concept / result / template / profile` の draft candidate と `BootstrapReviewItem` を作る。`FullPipeline` 前半と `Bootstrap` 部分実行を担当する
  concept 候補は現状 `concept_seed_path` で渡した seed JSON の補助を受けるが、seed は必須入力ではなく任意補助として扱う
  また `CandidateSimilarityService` により、候補統合ではなく確認用の `merge/alias/parent-child/related/review` グループを返し、`BootstrapReviewItem` から辿れるようにする
- `BootstrapDraftCompiler`: `concept_candidates.json` / `result_candidates.json` / `template_candidates.json` / `profile_rule_candidates.json` を temporary resource へ compile する
- `DraftEvaluationService`: `compile-draft` 後の temporary resource を使って extract の before / after を比較する。`Draft Evaluation` 部分実行を担当する
- `ApprovedResourceApplyService`: human review 後の approved candidate を approved resource に機械反映する。`candidate` status は対象外で、warning は削除理由ではなく review 補助として残す

## 補足

- `ExtractionResult.queue_handling_plans` は queue item ごとの次処理方針を表す。
- `QueueHandlingPlan` を通さずに queue item を直接 LLM に投げない。
- `LlmAssistPayloadService` は対象 fragment と前後 1 件ずつの局所文脈だけを扱う。
- bootstrap candidate は人間承認前提で扱い、approved concept / template / profile を直接更新しない。
- candidate similarity は機械判定の整理層であり、approved resource へ直接反映しない。類似理由と evidence を保持したまま AI補助・人間確認へ渡す。
- bootstrap 語彙候補向けに AI 整理を入れる場合も、文書全体ではなく候補語・短い周辺文・見出し程度の局所 payload だけを扱う。
- AI候補整理の手動実行では、互換用の `ai_review_inputs.json` に加えて `ai_merge_review_inputs.json` / `ai_split_review_inputs.json` を LLM 対象、`ai_context_review_items.json` / `ai_manual_review_items.json` を人間確認対象、`ai_review_input_skipped.json` を監査ログとして分ける。
- heuristic ParseService は lightweight backend のまま、述語正規化・複合名詞 chunk・助詞パターン shallow role で bootstrap 前段の候補品質を上げる。Sudachi は必須化しない。
- candidate の `role` / `review_priority` / warning は evidence を保持したまま downstream に渡す。warning は自動除外ではなく `BootstrapReviewItem` と LLM 補助の優先付け材料として使う。
- bootstrap 品質改善では、base heuristic は「汎用な検出機構と feature 抽出」を担当し、domain 固有の語彙意味づけや alias 収束は normalization / profile / resource で吸収する。必要に応じて technical document 向けの最低限の検出パターンは入れてよいが、正規化 canonical や policy 的な意味は base heuristic に埋め込まない。
- `ParseResult` の shape は backend で変えない。`tokens` は backend 依存でも、`chunks` / `shallow_roles` は常に同じ DTO として返す。
- `include-candidates` は検証用途に限る。candidate status を temporary resource に混ぜても approved resource へ反映した扱いにしない。
- generated temporary resource は approved resource と区別し、`concepts.merged.json` / `results.merged.json` / `templates.merged.json` / `document_profile.merged.json` として別ディレクトリへ出力する。
- profile resource は `shared_resources/profiles/base_profile.json`、`shared_resources/profiles/domains/*.json`、`shared_resources/profiles/documents/*.json`、`shared_resources/profiles/generated/*.draft.json` に分ける
- `shared_resources/profiles/generated/*.draft.json` は AI/機械生成の候補であり、人が削る前提の検証用とする。`status` は `draft` を基本とし、本解析の正本としては原則使わない
- `shared_resources/profiles/documents/*.json` は人確認済みの document profile とし、本解析ではこちらを優先して使う。`status=draft` のまま使う場合も、検証用の明示指定として扱う
- approved resource への実書き込みは dry-run 既定の `apply-approved` からだけ行い、`--write` を付けたときだけファイルを更新する。
- 診断結果の改善反映は `build-improvement-review` → `generate-improvement-patches` → `validate-improvement-patches` → `apply-improvement-patches --write` を基本導線とし、自動修正は行わない。
- generated profile draft の最低限フローは `bootstrap-profile` → 人間確認 → `promote-profile-terms` → `apply-approved --write` とする
- bootstrap seed は `shared_shared_resources/bootstrap/seeds/` 配下の JSON で管理するが、あくまで任意補助であり基本入力は元文書とする。
- `shared_shared_resources/normalization/*.json` は surface 置換ではなく cross-layer 名寄せ cluster として扱い、action / result の bridge はここで管理する。
- `T009` は「表セル由来の条件 + 義務」の暫定 template であり、`table_header` だけで表全体の意味を確定しない。抽出できても `review_queue` に流す前提で扱う。

## Profile CLI 運用

典型的な profile 運用は次の順で行う。

1. `bootstrap-profile` で対象文書から generated draft と `profile_term_suggestions.json` を作る
2. 人間が generated draft の不要語やカテゴリを削る
3. 本解析で使う内容を `shared_resources/profiles/documents/*.json` へ反映する
4. 再利用したい語だけ `promote-profile-terms` で `domains/*.json` へ昇格する
5. `apply-approved --write` で approved な profile rule / profile term diff を正本へ反映する

運用上の原則:

- base profile は汎用構造ルールだけを置き、用語リストは原則置かない
- domain/base を AI が直接更新しない
- generated draft をそのまま本解析へ使う場合は検証用と明示する
- `contextual_merge_blocklist` は既存互換のため読み込むが、新規設定では使わない
- effective profile では `context_terms` / `suppressed_terms` / `manual_terms` / `contextual_protected_terms` と合わせて merge 抑止語彙へ畳み込む

CLI 例:

```bash
python3 -m semantic_dsl_lab.interfaces.cli.main bootstrap-profile \
  docs/<target-document>.md \
  --domain-profile shared_shared_resources/profiles/domains/<domain-profile>.json \
  --output-dir tmp/profile-bootstrap

python3 -m semantic_dsl_lab.interfaces.cli.main promote-profile-terms \
  --source-profile shared_shared_resources/profiles/documents/<document-profile>.json \
  --target-domain-profile shared_shared_resources/profiles/domains/<domain-profile>.json \
  --term-type protected_phrases \
  --terms "<reusable-term-1>,<reusable-term-2>"
```

## AI候補整理の手動実行フロー

手動フローでは LLM runner を実装せず、JSON ファイルの入出力を固定して検証する。

1. bootstrap を実行して candidate / similarity / review item を出力する
   `analysis-session` を使う場合は、ここを session 作成時の rebuild で自動実行し、artifact を `sessions/<session-id>/artifacts/bootstrap/` へ置く
2. `build-ai-review-input` を実行して `ai_merge_review_inputs.json` / `ai_split_review_inputs.json` / `ai_context_review_items.json` / `ai_suppressed_items.json` / `ai_product_conflict_items.json` / `ai_manual_review_items.json` / `ai_review_queue_summary.json` を生成する。`ai_review_inputs.json` は互換用に残す
3. `ai_split_review_inputs.json` は `compile-split-suggestions` に渡し、deterministic な `ai_split_suggestions.json` / `ai_split_suggestions_validated.json` / `ai_split_compile_summary.json` を生成する。標準運用では `split` queue を LLM に流さない
4. `ai_merge_review_inputs.json` は `run-ai-candidate-review` に渡し、必要な場合だけ LLM へ流す
5. `validate-ai-suggestions` を実行して schema と `source_candidate_ids` を検証する
6. `ai_suggestions_validated.json` または `ai_split_suggestions_validated.json` を確認する
7. suggestion の `status=needs_review` を維持したまま人間確認へ回す。validator を通っても正本ではなく、context 候補は `ai_context_review_items.json`、suppressed 候補は通常レビュー対象外、vendor/product conflict は `ai_product_conflict_items.json`、どうしても曖昧なものだけ `ai_manual_review_items.json` を使って人間確認へ回す

運用上の注意:

- 手動 LLM 出力でも `approved` は使わず、valid な suggestion でも正本反映しない
- `source_candidate_ids` は機械側で `representative_candidate_id` / `merge_candidate_ids` / `separate_candidate_ids` から組み立て、`context_hints` 由来の文言を candidate_id なしで入れない
- `token` / `secret` / `credential` のような近接概念は安易に統合せず、粒度差や product 固有語なら deterministic `concept_split` または `product_conflict` を優先する
- `split` queue は同義 merge 判定ではなく、representative + separate を deterministic compile する標準フローとして扱う
- `context` / `suppressed` / `product_conflict` / `manual` は LLM 対象外にし、manual は最終避難先として極小化する
- `subspan_candidate` / `granularity_candidate` / generic warning を持つ候補が merge に入った場合は、自動統合を抑止して `needs_human_review` へ倒す
- 文脈語の merge 抑止語彙は service に直書きせず、effective profile の `context_terms` / `suppressed_terms` / `manual_terms` から導出する。`contextual_merge_blocklist` は互換維持用の deprecated field としてのみ扱う
- warning がある候補は削除根拠ではなく review 補助として `review_notes` に残す

## AI候補整理 runner

`run-ai-candidate-review` は review input JSON を LLM backend に流し、raw 保存 → repair/normalize → validate までを一括で行う。default は `queue_type=merge` のみ実行し、`split` を LLM に流すのは `--include-split-llm` を付けたときだけにする。`context` / `suppressed` / `product_conflict` は常に LLM 対象外、`manual` は `--include-manual-llm` を付けたときだけ許可する。validated suggestion でも正本ではなく、approved resource 反映は別工程の人間確認後に限る。

再現性のある比較には [run_ai_review_eval.py](/Users/naoki/Documents/Source/semantic-dsl-lab/scripts/run_ai_review_eval.py) を使う。これは LLM benchmark 用の固定フローで、default は `qwen3.5:4b` と `queue=split` で `bootstrap/`、`review/`、`run/`、`evaluation_summary.json` をまとめて出力する。標準運用の split queue は deterministic compile を使い、LLM benchmark とは分けて扱う。

`split` queue は [ai_candidate_split_suggestion_compiler.py](/Users/naoki/Documents/Source/semantic-dsl-lab/src/semantic_dsl_lab/services/ai_candidate_split_suggestion_compiler.py) が担当し、representative 以外を `separate_candidate_ids` に入れる。`merge_candidate_ids` は空にし、標準では `concept_split` を返す。context / weak / 動詞活用形 / 抽出ミスは `context` / `suppressed`、vendor/product conflict は `product_conflict`、代表不明など本当に限定されたものだけ `manual` に残す。

軽い再試行:

- backend error または `empty_suggestions` のときだけ `--max-retries` 回まで再試行する
- 再試行しても改善しない batch は `partial` / `invalid` のまま人間確認へ回す
- `ai_llm_raw_responses.json` には retry attempt も含めて保存する

出力ファイル:

- `ai_llm_raw_responses.json`: backend ごとの raw response。失敗時も error response として保存する
- `ai_suggestions_repaired.json`: repair/normalize と compile 後の draft suggestion。LLM の簡略 decision を既存 suggestion schema へ寄せ、semantic consistency guard もここで適用する
- `ai_suggestions_validated.json`: validator 通過後の batch。`raw_review_notes` は残すが `_semantic_guard_flags` のような内部 field は残さない
- `ai_suggestion_validation_summary.json`: valid / partial / invalid 集計。guard 件数も含む
- `ai_llm_run_summary.json`: backend / model / raw error 数に加え、semantic guard の適用件数を含む実行集計
- `ai_review_queue_summary.json`: merge / split / context / manual の input 件数、candidate 件数、queue reason 集計

empty batch の扱い:

- repair 後に `suggestions=[]` になった batch は `valid` にしない
- validator は `reason_code=empty_suggestions` を付けて `partial` に倒す
- `empty_suggestion_batches` / `needs_manual_review_batches` を summary に出し、人間確認へ回す

mock backend 例:

```bash
python3 -m semantic_dsl_lab.interfaces.cli.main run-ai-candidate-review \
  --review-input-file /tmp/semantic-dsl-ai-review-input/ai_merge_review_inputs.json \
  --prompt-file prompts/ai_candidate_review_prompt.md \
  --backend mock \
  --queue merge \
  --max-retries 1 \
  --output-dir /tmp/semantic-dsl-ai-review-run \
  --max-inputs 2
```

Ollama backend 例:

split compile 例:

```bash
python3 -m semantic_dsl_lab.interfaces.cli.main compile-split-suggestions \
  --split-input-file /tmp/semantic-dsl-ai-review-input/ai_split_review_inputs.json \
  --output-dir /tmp/semantic-dsl-split-suggestions
```

固定手順の評価例:

```bash
python3 scripts/run_ai_review_eval.py \
  docs/<target-document>.md \
  --output-dir /tmp/semantic-dsl-ai-review-eval
```

repair/normalize の役割:

- 単体 object や field ぶれを validator に渡しやすい shape へ寄せる
- `representative_candidate_id` / `merge_candidate_ids` / `separate_candidate_ids` から `source_candidate_ids`、`representative_concept_id`、`canonical_name`、`type`、surface list を機械補完する
- `approved` は `needs_review` に丸める
- `review_notes` / `evidence` / candidate ref の型ずれだけでなく、`concept_alias` / `concept_group` / representative / review_notes の明らかな不整合も補正する
- risky / generic / subspan / granularity / context-role 候補は merge から separate へ移し、代表候補が危険なら safer candidate へ差し替える
- review_notes は補正後の fields から machine-generated note を組み立て、矛盾する LLM note は `raw_review_notes` に退避する
- concept の採否や統合可否の意味判断は自動確定しない

LLM に期待する最小出力:

- `suggestion_type`
- `representative_candidate_id`
- `merge_candidate_ids`
- `separate_candidate_ids`
- `review_notes`
- `confidence`

`batch_id` / `input_id` / `group_id` / `status` / `source_candidate_ids` / `representative_concept_id` / `canonical_name` / `type` は機械側で付与または補完する。

CLI 例:

```bash
python3 -m semantic_dsl_lab.interfaces.cli.main build-ai-review-input \
  --bootstrap-dir /tmp/semantic-dsl-bootstrap-no-seed-rerun \
  --output-dir /tmp/semantic-dsl-ai-review-input \
  --max-candidates-per-input 10 \
  --max-inputs 5

python3 -m semantic_dsl_lab.interfaces.cli.main validate-ai-suggestions \
  --input-file /tmp/semantic-dsl-ai-review-input/ai_suggestions.json \
  --review-input-file /tmp/semantic-dsl-ai-review-input/ai_review_inputs.json \
  --output-dir /tmp/semantic-dsl-ai-review-validated
```

この段階では local runner / external runner は未実装とし、validator を通った suggestion だけを人間確認の入力に使う。
- `SET / CLEAR` は予約ノードとして維持する。default template はまだこれらを emit しないが、DSL / 再生成 / Link では将来利用に備えた下流対応を入れている。

Python 実装のモジュール分割やディレクトリ構成は [python-architecture.md](python-architecture.md) に分けてある。
