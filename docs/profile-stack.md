# Profile Stack

## 目的

`ProfileStack` は runtime が参照する profile 層の正準入力である。
`base_profile_path` と leaf 1 個だけを渡す形ではなく、base と overlay 群を順序付き stack として扱う。

この文書は現行実装の説明ではなく、これから導入する予定の契約案を定義する。
現時点の runtime はまだ `base + leaf 1 個` 前提であり、stack 全体の解決契約は未実装である。

本契約は、bundle に `base / domain / document` の複数層が存在しても、runtime 側が leaf 1 個しか見ない状態を防ぐために導入する。

## 構造

`ProfileStack` は次を持つ。

- `base_profile_path`
- `overlay_profile_paths`

`base_profile_path` は必須である。
`overlay_profile_paths` は 0 個以上の順序付き list である。

## 解決順序

merge 順序は次に固定する。

`base -> overlays[0] -> overlays[1] -> ...`

後ろの overlay ほど後段の層であり、先行層を前提に差分を重ねる。

## 想定例

- `base + []`
- `base + [domain]`
- `base + [domain, document]`
- `base + [domain, generated]`

runtime が正準入力として受けるのは leaf path ではなくこの stack である。

## field ごとの merge 規則

少なくとも次の field ごとに merge 規則を固定する。

### `rules`

`rules` は順序保持マージとする。
前段層の rule list を保持しつつ、後段層の rule list を後ろへ加える。

rule の意味的な競合解決は `action`、`priority`、`pattern`、runtime evaluator に委ねる。
stack merge の段階では rule list の順序を壊さない。
同一 `rule_id` が stack 内に再登場した場合は append せず validation error とする。
同値 rule を別 `rule_id` で重ねる場合は許容するが、自動統合は行わない。

### `ai_candidate_review`

`ai_candidate_review` は subfield ごとの差分 merge とする。
例えば `protected_phrases`、`context_terms`、`suppressed_terms`、`manual_terms` はそれぞれ独立に解決する。

各 subfield が add/remove 形式を持つ場合、後段層は前段層に対する差分として解決する。
単純な object 丸ごと置換にはしない。

merge の canonical 規則は次に固定する。

- `add` は append ではなく stable dedupe union する
- `remove` は union 後の値から除去する
- 空配列は「何もしない」を意味し、「明示的に空へ上書き」は意味しない
- `add/remove` を持たない未知 subfield は validation error とする

例:

- base: `context_terms.add = ["監査"]`
- overlay: `context_terms.add = ["通知", "監査"]`
- overlay: `context_terms.remove = ["監査"]`
- result: `["通知"]`

### `target_document`

`target_document` は `document` / `generated` profile でのみ許可する。
複数 overlay が `target_document` を持ち、値が衝突した場合は error とする。

### 未知 field

未知 field は preserve せず validation error を基本とする。
stack merge のたびに意味不明な field を温存しない。
これは導入予定の validation rule であり、現行 model validation が同じ挙動をしていることを意味しない。

## validation 規則

少なくとも次を error とする。

- `base_profile_path` が base profile でない
- overlay 内に循環がある
- 同一 `profile_id` が stack 内で重複する
- `target_document` が不正な型で出現する
- overlay 順序と `extends` 関係が矛盾する

## overlay と `extends`

各 profile の `extends` は、その profile がどの親 profile を期待しているかの整合確認に使う。
ただし runtime 正準入力は `ProfileStack` であり、leaf path 単独から逆算して stack を暗黙再構成してはならない。

`ProfileStack` の構築時に、stack 順序と `extends` の対応が検証に通る必要がある。

## runtime 契約

runtime 側は `ProfileStack` を受け取って `EffectiveProfile` を組み立てる。
`EffectiveProfileService` は「base + leaf 1 個」前提ではなく、stack 全体の解決を責務とする。

## Profile と EnginePolicy の責務境界

`Profile` と `EnginePolicy / RuleSet` は別物として扱う。

`Profile` が持つ責務:

- 文書・ドメイン固有の上書き / 追加 / 抑制
- `protected_phrases` / `context_terms` / `suppressed_terms` / `manual_terms`
- `base -> domain -> document -> generated` の差分 merge 対象

`EnginePolicy / RuleSet` が持つ責務:

- parser / splitter / extractor / scorer の既定 heuristic
- service 本体に固定値を置かず default resource で現行挙動を再現すること
- runtime が service 起動時に読み込む既定 policy / ruleset

対応する engine policy は次の通り。

- `ParseService`: `HeuristicRuleSet` と predicate surface normalization resource と role pattern resource `#21 #22 #23`
- `FragmentService`: `ClauseSplitRuleSet` `#24`
- `CandidateSimilarityService`: `SimilarityPolicy` `#25`
- `ConceptCandidateExtractor`: `CandidateExtractionPolicy` `#26`
- `SpecKnowledgeIndexService`: `SpecKnowledgePolicy` `#28`

適用順は次に固定する。

1. Engine default `RuleSet / Policy` を読む
2. resource bundle / profile stack を解決する
3. profile term による文書・ドメイン固有の追加調整を適用する
4. service は resolved engine policy と effective profile を使って処理する

判断基準:

- 汎用 stopword / suffix / threshold / scoring weight / shallow role pattern は `EnginePolicy`
- glossary / rationale / unresolved の既定判定語や分類 regex は `EnginePolicy`
- 文書固有の抑止語・保護語・手動確認語は `Profile`
- 迷う場合は、複数文書に共通する parser 挙動なら `EnginePolicy`、対象文書だけの運用判断なら `Profile`

ハードコード禁止方針:

- service 本体にドメイン語・汎用 stopword・threshold・suffix を追加しない
- 既定 heuristic を増やす場合は default policy / resource を更新する
- 文書固有の調整は profile に入れる
- service の分岐追加ではなく policy / ruleset / profile のどこに属するかを先に決める

## session との関係

session は `ResolvedResourceBundle` の一部として `ProfileStack` を保存する。
rebuild 時は leaf profile path を再探索するのではなく、保存済み stack をそのまま使う。

## 責務外

`ProfileStack` は次を責務外とする。

- concept / result / template resource の解決
- approved resource への昇格判断
- profile 内容のドメイン妥当性評価
- rule 適用結果の意味判断

これらは別 service または別契約で扱う。
