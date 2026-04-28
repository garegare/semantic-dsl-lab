# Traceability and Links

## AST 内 provenance

AST ノードは `AstNodeProvenance` を持つ。

- `source_fragment_id`
- `source_block_id`
- `span`
- `evidence_refs`

この provenance は「その AST ノードが元文のどこから来たか」を追うための内部情報で、外部公開用 link とは役割を分ける。

## External Link

`Link` は `Rule` と他の実体の関係を表す保存データ。

現行モデルでは `from_type / from_id / to_type / to_id / role / evidence` を持ち、`confirmed` / `candidate` / `needs_review` を区別する。

主な link は次の通り。

- `Rule -> concept`
- `Rule -> result`
- `Rule -> context`
- `Rule -> table_header`
- `Rule -> DocumentBlock`
- `Rule -> Fragment`
- `Rule -> Rule`

## rule -> fragment / concept / document block

`LinkService` は、まず AST と fragment 文脈から確定できる link を作る。

`Rule` 側にも `source_refs` と `stage1_link_ids` を保持し、rule 単体から元 fragment / block / stage1 link を逆参照できるようにする。

- `derived_from`
- `source_fragment`
- `source_block`
- `actor`
- `action`
- `object`
- `condition.*`
- `target`
- `heading_context`
- `table_header`

`T009` のような表由来 rule は stage1 link が張れても意味確定とは見なさない。`table_header` は traceability 用の局所 link であり、row / column / cell 全体の意味解釈を代表しない。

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

## Link 生成 stage1 / stage2

- stage1: AST と fragment から局所的に作れる link を生成する
- stage2: 複数 `Rule` をまたぐ関係や文書レベルの集約 link を作る

stage1 は現在の `LinkService.build()` に相当し、stage2 は `RuleRelationResolver.resolve()` に相当する。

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
