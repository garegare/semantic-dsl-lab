# Resolved Resource Bundle

## 目的

`ResolvedResourceBundle` は、ある実行で runtime が参照する resource 文脈を正準化した契約である。
CLI 引数、session 設定、repo fallback を各 command が個別に解釈するのではなく、一度だけ解決した bundle を下流へ渡す。

この文書は現行実装の説明ではなく、これから導入する予定の契約案を定義する。
現時点の runtime はまだ個別 path 入力と repo default fallback を前提にしており、本契約とは一致していない。

本契約の主目的は次の 3 つである。

- runtime が何を読んだかを再現可能にする
- `shared_resources/` 直参照を fallback 専用へ下げる
- `analysis-session` が resource 文脈込みで rebuild できるようにする

## 正準責務

`ResolvedResourceBundle` は次を保持する。

- `profile_stack`
- `concepts_path`
- `results_path`
- `templates_path`
- `normalization_dir`
- `concept_registry_ref`
- `materialized_registry_view_path`
- `resolved_at`
- `resolution_sources`
- `input_overrides`

`ResolvedResourceBundle` は「何を読むか」を表す runtime source であり、書き込み先契約ではない。
approved resource 反映は別契約の `PromotionTarget` で扱う。

## 解決責務主体

bundle の materialize は CLI や個別 command ではなく、専用 resolver service が担当する。

- CLI は raw input を集める
- session は保存済み bundle と input overrides を持つ
- resolver service が `ResolvedResourceBundle` を 1 回だけ組み立てる
- pipeline / service は解決済み bundle を受け取る

これにより、bundle 解決ロジックが `extract`、`bootstrap`、`evaluate-draft`、`analysis-session rebuild` に再分散するのを防ぐ。

## 解決優先順位

bundle 解決の優先順位は次の通り。

1. CLI で明示指定された input overrides
2. session が保持する saved bundle または session-level overrides
3. repo default fallback

resolver service は、どの項目がどの入力源で決まったかを `resolution_sources` に残さなければならない。

## override と再解決単位

saved bundle に対して CLI override を与えた場合、resolver service は指定された項目だけを局所置換してはならない。
依存グループ単位で再解決する。

少なくとも次の依存グループを持つ。

- `profile_group`
  - `profile_stack`
- `resource_group`
  - `concepts_path`
  - `results_path`
  - `templates_path`
  - `normalization_dir`
- `registry_group`
  - `concept_registry_ref`
  - `materialized_registry_view_path`

ある項目が override されたときは、その項目が属する依存グループ全体を再解決しなければならない。
これにより、`profile_stack` だけ新しくて `normalization_dir` や registry runtime view は旧 session のまま、という不整合 bundle を防ぐ。

## input overrides

`input_overrides` は未解決のユーザー指定値を保持する。
少なくとも次を区別できる shape にする。

- raw user input
- resolved value
- resolution source

これにより session inspect 時に「何を指定したか」と「最終的に何が採用されたか」を見分けられる。

## resource entry と provenance

bundle は bundle 全体の tier だけでなく、各 resource entry ごとの provenance を扱える前提とする。
例えば bundle 全体が session 実行用でも、次のような混在を許す。

- `concepts_path` は shared 参照
- `document_profile_path` は session-local override
- `normalization_dir` は repo default fallback

runtime source は単一 tier のコピーではなく、entry ごとの参照解決結果として扱う。

## concept_registry_ref

`concept_registry_ref` は単なる path ではなく参照型である。
少なくとも次の 3 種を持つ。

- `none`
- `shared_registry_path`
- `session_registry_patch_manifest`

`session_registry_patch_manifest` は patch file 群の暗黙列挙ではなく、順序付き patch 一覧を持つ manifest を指す。
session patch は runtime が直接読む正本ではない。
runtime view として使う前に、manifest に従って compile / resolve しなければならない。

## registry runtime view

extract runtime に渡す registry は、最終的に registry 本体 view でなければならない。

- shared registry の場合はそのまま読む
- session patch manifest の場合は compile / resolve 後の runtime view を読む
- patch manifest 自体を extract runtime が直接読む契約にはしない

`materialized_registry_view_path` は、この runtime view の実体を指す resolved bundle entry である。
manifest と runtime view を同一 entry として扱ってはならない。

## registry runtime view の lifecycle

`session_registry_patch_manifest` を使う場合、resolver service は manifest を compile / resolve して `materialized_registry_view_path` を生成する。

- runtime view は manifest とは別の materialized entry として扱う
- runtime view は session に保存してよい
- rebuild は保存済み runtime view を再利用してよい
- manifest または依存 patch が変わったときだけ runtime view を再生成する

extract runtime は `concept_registry_ref` ではなく `materialized_registry_view_path` を読む。

これにより、approved 前の patch や suggestion を正本扱いせずに再現性を確保できる。

## phase 所属

主要項目の phase 所属は次の通り。

| item | read phase | persisted_in_session |
| --- | --- | --- |
| `profile_stack` | bootstrap / extract / evaluate | yes |
| `concepts_path` | bootstrap / extract / evaluate | yes |
| `results_path` | bootstrap / extract / evaluate | yes |
| `templates_path` | bootstrap / extract / evaluate | yes |
| `normalization_dir` | bootstrap / extract / evaluate | yes |
| `concept_registry_ref` | extract / evaluate | yes |
| `concept_seed` | bootstrap only | no in bundle |

`concept_seed` は `ResolvedResourceBundle` ではなく bootstrap phase 専用入力として扱う。

## session 保存

`analysis-session` は少なくとも次を保持する。

- `ResolvedResourceBundle` 本体
- `input_overrides`

rebuild は当時の saved bundle を優先し、repo default を再探索して再現性を壊してはならない。
明示的に re-resolve を要求したときだけ resolver service を再実行する。

## CLI 契約

CLI は将来的に少なくとも次を分離する前提とする。

- `--resource-bundle`
- `--promotion-target`

`--resource-bundle` は runtime source を指す。
`--promotion-target` は approved 反映先を指す。
両者は同一でなくてよい。
write 系 command では `--promotion-target` を明示指定必須にするのを基本とし、session/default からの暗黙補完は行わない。

## 責務外

`ResolvedResourceBundle` は次を責務外とする。

- resource 内容そのものの妥当性検証
- approved / draft の意味判断
- shared resource への書き込み判断
- profile merge ルールの定義詳細

これらは別契約または validator service で扱う。
