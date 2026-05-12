# Traceability and Links

## AST 内 provenance

AST ノードは `AstNodeProvenance` を持つ。

- `source_fragment_id`
- `source_block_id`
- `span`
- `evidence_refs`

この provenance は「その AST ノードが元文のどこから来たか」を追うための内部情報で、外部公開用 link とは役割を分ける。

external adapter 経路では page / sheet / table / row / column / cell の詳細 locator を AST へ直書きせず、まず `DocumentBlock.metadata` と `source_element_ids` に保持する。
AST provenance は従来どおり `source_block_id` / `source_fragment_id` / `span` を主軸にし、必要なら `Rule -> DocumentBlock` trace から upstream locator へ辿る。

## External Link

`Link` は `Rule` と他の実体の関係を表す保存データ。

現行モデルでは `from_type / from_id / to_type / to_id / role / evidence` を持ち、`confirmed` / `candidate` / `needs_review` / `rejected` を区別する。

主な link は次の通り。

- `Rule -> concept`
- `Rule -> result`
- `Rule -> context`
- `Rule -> table_header`
- `Rule -> DocumentBlock`
- `Rule -> Fragment`
- `Rule -> Rule`

## Spec Knowledge Node

`SpecKnowledgeNode` は `AnalysisFragment` を一般化した仕様知識 index で、`spec_knowledge_nodes.json` と `spec_knowledge_summary.json` に出力する。

- `rule` node は `structure.type=ast` として既存 `Rule` / `AST` を参照する
- `glossary` node は `structure.type=definition` として用語定義を保持する
- `glossary` node は `structure.term` に抽出語を持ち、subject を即確定できない場合は `structure.subject_candidates` と `needs_review` で候補提示に倒す
- `rationale` node は `SpecKnowledgeLink(role=explains)` で直前 rule などへ説明関係を張れる
- `unresolved` node は AST がなくても `needs_review` のまま残す

AST 内 provenance と `Link` に加えて、この index を持つことで「AST に落ちなかったが仕様上重要な断片」を後段診断へ渡せる。

`AstQualityAnalyzer` は `spec_knowledge_nodes` を入力に受け取れる。これにより、AST だけでは見えない次の診断を追加できる。

- rule があるのに rationale がない
  `SpecKnowledgePolicy` で disabled にでき、必要なら `rule` / `target_group` / `section_group` 単位へ集約する
- concept が rule で使われているのに glossary がない
- unresolved node が残っている
- rationale / assumption / constraint / example / note が rule に結び付いていない

## rule -> fragment / concept / document block

`LinkService` は、まず AST と fragment 文脈から確定できる link を作る。

`Rule` 側にも `source_refs` と `stage1_link_ids` を保持し、rule 単体から元 fragment / block / stage1 link を逆参照できるようにする。

- `derived_from`
- `source_fragment`
- `source_block`
- `actor`
- `action`
- `object`
- `modifier.*`
- `condition.*`
- `target`
- `heading_context`
- `table_header`

`T009` のような表由来 rule は stage1 link が張れても意味確定とは見なさない。`table_header` は traceability 用の局所 link であり、row / column / cell 全体の意味解釈を代表しない。

Rule 系 AST node の `modifiers` は stage1 link でも追跡する。`modifier.medium` や `modifier.manner` のように role を分け、`C_*` は `concept` link、`RESULT_*` は `result` link として扱う。

AST ノードの provenance と、外部 link の役割を混同しないことが重要。

補足:

- `to_type=concept` は `C_*` の concept id のみを指す
- `to_type=result` は `RESULT_*` の result id のみを指す
- 見出し文字列や table header の自然語は `context` / `table_header` に分け、concept link と混ぜない

## rule -> rule

`Rule -> Rule` は、例外関係、依存関係、上書き関係、参照関係を表す。

現行実装では `RuleRelationResolver` が stage2 として候補 link を作る。

- `ただし` は `exception_of`
- `上記` / `当該` は `refers_to`
- `同様` は `same_as`

これらは最初から確定 link にせず、`candidate` または `needs_review` として保持する。

Rule 間 link は人間確認前に `confirmed` にしない。`confidence` / `status` / `source` / `evidence` を落とさず保持し、review の判断根拠に使う。

## Link 生成 stage1 / stage2

- stage1: AST と fragment から局所的に作れる link を生成する
- stage2: 複数 `Rule` をまたぐ関係や文書レベルの集約 link を作る

stage1 は現在の `LinkService.build()` に相当し、stage2 は `RuleRelationResolver.resolve()` に相当する。

MVP では stage1 link は原則 `confirmed` とし、stage2 の Rule 間 link は `candidate` / `needs_review` として review 導線へ流す。

## Link review flow

候補 link は生成して終わりではなく、`LinkReviewItem` に変換して人間確認へ載せる。

- 対象は主に `candidate` / `needs_review` の link
- 現状の主対象は stage2 の `Rule -> Rule` link
- `confirmed` link は通常 `LinkReviewItem` を作らない

`LinkReviewService` は候補 link から次を組み立てる。

- `review_id`
- link の要約 summary
- `confidence` / `status` / `source` / `evidence`

summary は例えば次の形になる。

- `R-002 candidate exception_of R-001 confidence=0.72`
- `R-003 needs_review refers_to R-001 confidence=0.58`

`LinkReviewDecisionService` は review 結果を link に反映する。

- approve: `Link.status = confirmed`
- reject: `Link.status = rejected`
- edited: 現状は未実装

`ReviewItem.related_link_review_ids` と `ParseTrace.link_review_summary` から、rule review と link review を相互に辿れるようにする。

## LinkQueryService

採用済み link を後段で使う入口として `LinkQueryService` を置く。

基本対象は `confirmed` link で、必要な場合だけ `include_candidates=True` で `candidate` / `needs_review` を含める。

最小 API は次の通り。

- `find_rules_by_concept(concept_id)`
- `find_source_refs_by_rule(rule_id)`
- `find_related_rules(rule_id, include_candidates=True)`
- `find_concepts_by_rule(rule_id)`

用途の例:

- `C_LOGIN` に関連する rule を集める
- `R-001` の元 `AnalysisFragment` / `RawFragment` / `DocumentBlock` を追う
- `R-002` の `exception_of` / `refers_to` / `same_as` 候補を確認する
- `R-001` が使う concept link を後段の review や fallback で再利用する

## stage2 の候補数上限

`RuleRelationResolver` は 1 つの relation marker ごとに、参照候補を最大 3 件まで返す。

3 件に絞る理由は次の通り。

- review 画面で人が比較可能な件数に抑える
- 直前 rule だけに固定せず、近傍の有力候補は残す
- 同一 heading や shared concept による別候補を保持しつつ、ノイズを増やしすぎない

候補の優先順位は confidence で決める。confidence は主に次の要素で調整する。

- rule distance が近い
- `heading_path` が一致する
- stage1 の concept link に shared concept がある

上限 3 件は「正解候補を 1 件に決め打ちしないが、review 可能性は保つ」ための運用上の上限であり、意味的な上限ではない。必要なら将来は UI と合わせて見直す。
