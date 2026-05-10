# Promotion Target

## 目的

`PromotionTarget` は approved candidate をどこへ反映してよいかを定義する書き込み先契約である。
runtime source と shared 正本反映先を分離し、session-local bundle を渡したまま誤って shared 更新や session 更新を行う事故を防ぐ。

この文書は現行実装の説明ではなく、これから導入する予定の契約案を定義する。
現時点の `apply-approved` は通常の resource path をそのまま write 先に受ける実装であり、本契約とは一致していない。

## 基本原則

- `runtime_source` は読む束である
- `promotion_target` は書く束である
- 両者は同一でなくてよい

`apply-approved` は runtime source bundle を直接書き換えてはならない。
必ず `PromotionTarget` を明示的に受け取り、その対象だけを更新する。

## 構造

`PromotionTarget` は少なくとも次を持つ。

- `target_type`
- `concepts_path`
- `results_path`
- `templates_path`
- `profiles_root` または `document_profile_path` / `domain_profile_path`
- `concept_registry_target`
- `writable_phases`

`target_type` は少なくとも次を区別できる形にする。

- `shared_resources`
- `shared_registry`
- `session_local_only`

profile target は曖昧な path 群ではなく、排他的 union として扱う。
少なくとも次を区別できる形にする。

- `shared_domain_profile_target`
- `shared_document_profile_target`
- `shared_generated_profile_target`
- `session_local_profile_target`

1 つの `PromotionTarget` で複数の profile target union を同時指定してはならない。

## profile 昇格先

profile 種別ごとの許可行き先は次に固定する。

| source kind | allowed target |
| --- | --- |
| `generated` | `shared_document_profile_target`, `session_local_profile_target` |
| `document` | `shared_document_profile_target`, `shared_domain_profile_target` |
| `domain` | `shared_domain_profile_target` |

`generated` から `shared_domain_profile_target` へ直接昇格してはならない。

## phase ごとの write policy

書き込み可能先は phase ごとに固定する。

| phase | write target |
| --- | --- |
| `bootstrap` | `artifacts/bootstrap/` のみ |
| `compile-draft` | `tmp_resources/` のみ |
| `analysis-session rebuild` | `artifacts/` のみ |
| `apply-approved` | `PromotionTarget` のみ |

この表にない phase は resource 正本更新を行ってはならない。
`writable_phases` は phase table の再掲ではなく、ある `PromotionTarget` がどの phase に利用されてよいかを示す target-local 制約である。
全システムの write policy はこの phase tableが正本であり、`writable_phases` はその範囲を拡張してはならない。

## apply-approved 契約

`apply-approved` は次を守る。

- approved 判定済み candidate だけを扱う
- dry-run を既定にする
- `--write` なしで shared resource を更新しない
- runtime source bundle の path を書き込み先として流用しない

`apply-approved` が参照するのは candidate source と runtime source であり、実際の更新先は常に `PromotionTarget` である。

## concept registry 昇格

concept registry は shared 正本更新と session patch artifact を分離する。

- session では patch manifest や patch artifact を持つ
- approved 前に shared registry 本体を書き換えない
- shared registry 更新は `PromotionTarget` を通す

session patch manifest から shared registry 本体への反映は、専用の昇格工程でのみ行う。

## profile 昇格

profile 昇格でも runtime source と promotion target を混同しない。

- session-local generated/document profile を runtime source として読んでよい
- それをそのまま shared profile 正本とみなしてはならない
- shared domain/document profile への反映は `PromotionTarget` 指定時だけ行う

## CLI 契約

CLI は `--resource-bundle` と `--promotion-target` を別引数として扱う前提にする。
resource を読めることと、そこへ書いてよいことは同一条件ではない。
write 系 command では `--promotion-target` を必須とする。

## 責務外

`PromotionTarget` は次を責務外とする。

- runtime source の解決
- profile stack の merge
- approved 判定の意味判断
- candidate 妥当性 validation

これらは `ResolvedResourceBundle`、`ProfileStack`、review/validator 側の責務である。
