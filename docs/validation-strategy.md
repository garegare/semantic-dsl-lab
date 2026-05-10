# Validation Strategy

## ValidationSet

`ValidationSet` は、template や profile 変更時の回帰確認に使う固定サンプル群。

`ValidationCase` には次のような期待値を置く。

- `expected_blocks`
- `expected_fragments`
- `expected_template_id`
- `expected_ast`
- `expected_dsl`
- `expected_generated_text`
- `expected_unresolved`
- `expected_needs_context`
- `expected_blocking_issues`
- `expected_warning_issues`

## expected_blocks

`expected_blocks` は、文書パース後の block 構造が崩れていないかを見るための期待値。

特に見出し、段落、表、箇条書き、ネスト構造の regression に効く。

## 大規模文書テスト

大きい文書は、次の観点で分けて確認する。

- 分割数が想定外に増えないか
- `fallback_queue` が爆発しないか
- `review_queue` が全件化しないか
- 文脈が切れた fragment を誤って AST 化しないか

## 境界ケーステスト

境界ケースは、次のような入力を優先する。

- ただし書き
- 例外節
- 省略参照
- 表のヘッダ欠落
- 表由来 template の暫定 AST 化
- ネストした list item
- note の適用範囲

## regression test 方針

回帰テストは、1 つの大きな end-to-end テストだけに寄せない。

- document validation
- fragment validation
- candidate graph
- pipeline
- ast quality analyzer
- profile improvement
- boundary cases

加えて、代表仕様については `元文 -> AST -> DSL -> 再生成文 -> ReviewItem` の round-trip を固定し、template / AST / regeneration のどこが崩れたか分かる粒度で確認する。

`T009` のような表由来 template は、AST 化できても `review_queue` に必ず載ることを期待値に含める。

のように段階ごとに分けて、壊れた場所が分かる形にする。

## AI Candidate Review Guard

`run-ai-candidate-review` の repair/normalize では、schema 通過だけでなく suggestion の整合性も確認する。

- `queue_type=merge` は同義・表記ゆれ専用とし、context / subspan / granularity が混ざった suggestion を guard で split 側へ寄せる
- `queue_type=split` は merge しない前提で扱い、`merge_candidate_ids` より `separate_candidate_ids` の整合性を重視する
- `queue_type=split` は標準フローでは deterministic compile を使い、LLM に自由整理させない
- `queue_type=context` / `manual` は default では LLM 実行せず、人間確認前提の review item として残す
- review input builder は mixed batch を graph decomposition し、hub/generic node と weak context/subspan leaf を core component から外して queue を作る
- 比較評価は [run_ai_review_eval.py](/Users/naoki/Documents/Source/semantic-dsl-lab/scripts/run_ai_review_eval.py) の fixed flow を使う。これは LLM benchmark 用で、default の `qwen3.5:4b` / `queue=split` / `usable_without_edit` 集計を固定する。標準運用の split queue は deterministic compile を使い、benchmark と切り分ける
- `concept_alias` / `concept_group` が separate 候補を持つときは `concept_split` へ補正する
- context / role 寄り候補や `related_context_candidate` は merge から separate へ移す
- risky / generic / subspan / granularity 候補は merge から separate へ移す
- representative が risky または動詞活用形寄りなら、より安全な candidate へ差し替える
- review_notes は補正後 fields を正として機械生成し、矛盾した LLM note は `raw_review_notes` へ退避する
- bootstrap 抽出時点でも、effective profile の `context_terms` / `suppressed_terms` / `manual_terms` を warning と priority cap に反映して review noise を減らす
- 文脈語の blocklist は effective profile の `context_terms` / `suppressed_terms` / `manual_terms` から導出し、domain ごとの差分は profile で吸収する。`contextual_merge_blocklist` は互換維持用の deprecated field として warning 対象にする
- 将来 protected singleton の個別 override が必要になっても、`ID` のような短く多義的な語は無条件 protected にしない

split compile の期待:

- representative を deterministic に選ぶ
- `merge_candidate_ids` は空にする
- representative 以外は `separate_candidate_ids` に入れる
- context / weak 候補も merge に入れず separate に寄せる
- 代表不明や候補過多のときだけ `needs_human_review` に倒す

validation summary と run summary では、上記 guard の適用件数も監視対象にする。

## Concept Registry Validation

Concept Registry は concept 辞書と別に正本検証を持つ。

- `concept_id` 重複を許容しない
- active concept 間で canonical name / alias の正規化重複を許容しない
- `not_alias` relation と alias 集合が矛盾しないことを確認する
- patch validate は `create_concept` / `add_alias` / `add_relation` / `add_merge_block` の必須 field と参照先 concept を確認する
- patch 適用後の registry 全体も再検証してから保存する

抽出系では `ConceptRegistryResolver` により、slot が `C_AUTO_*` でも alias や canonical name から approved concept_id に寄せられることを回帰テストで固定する。

さらに次を回帰テストに含める。

- `not_alias` / `merge_block` に反する suggested concept_id は `blocked_by_merge_guard` として document-local fallback に倒す
- deprecated concept が AST に残った場合は `deprecated_concept_in_ast:<concept_id>` を review reason に載せる
- `analyze-ast-quality` は coverage summary、contradiction、unresolved concept、unparsed fragment を最小 fixture で固定する
