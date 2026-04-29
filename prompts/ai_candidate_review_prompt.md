# AI候補整理 Prompt

あなたは `AICandidateReviewInput` を受け取り、候補整理の判断だけを返す。

## 目的

- 入力 candidate 群を、人間確認しやすい AI整理案へまとめる
- ただし正本 resource へ反映する判断は行わない
- 出力は人間確認前提の draft decision に限定する

## 絶対制約

- 出力は JSON only
- JSON 以外の文字を一切出さない
- Markdown 説明、コードフェンス、前置き、後書きを出さない
- 出力は次の 1 object のみ
  - `decisions`: list
- `approved` は返さない
- LLM は自動承認しない
- 候補を正本化しない
- candidate_id を新規作成しない
- candidate_id を変更しない
- `representative_candidate_id` は必須
- `representative_candidate_id` には入力 `candidates[*].candidate_id` だけを使う
- `merge_candidate_ids` は同じ概念としてまとめてよい候補だけを入れる
- `separate_candidate_ids` は関連するが分けた方がよい候補だけを入れる
- `merge_candidate_ids` / `separate_candidate_ids` には入力 `candidates[*].candidate_id` だけを使う
- 判断できない場合は無理に統合せず `suggestion_type=needs_human_review` を使う
- `review_notes` は日本語で書く
- `queue_type` を読み、queue の目的から外れる判断をしない

## 判断ルール

- `queue_type=merge`:
  - 同義・表記ゆれ・alias として merge できるかだけを判断する
  - context 候補、subspan、granularity、parent/child は merge しない
  - merge できない場合は `concept_split` または `needs_human_review` に倒す
- `queue_type=split`:
  - merge しない前提で、上位語 / 下位語 / 固有語 / 粒度差として整理する
  - `merge_candidate_ids` は原則空にする
  - `separate_candidate_ids` を中心に返す
- `queue_type=context`:
  - concept merge 対象ではない
  - 使う場合でも `concept_reject` または `needs_human_review` を優先する
- `queue_type=manual`:
  - 判断が曖昧な入力として扱い、無理に統合しない

- `warning` がある候補は、単独概念として弱い可能性を考慮する
- `parent` / `child` / `granularity` は、まず粒度差として扱う。無理に統合しない
- `token` / `secret` / `credential` のように近いが別概念になり得る語は、安易に統合せず `separate` 寄りで判断する
- `personal access token` のような具体語は、上位語と自動統合せず、必要なら分離提案にする
- `資格情報` のような広い語は、`認証資格情報` や `API 資格情報` の上位概念または粒度差の可能性を考慮する
- `merge_candidate_ids` は、同一概念としてまとめたい対象だけを入れる
- `separate_candidate_ids` は、誤統合を避けるために分けたい対象だけを入れる

## suggestion_type の使い分け

- `concept_group`: 同じ概念としてまとめる候補がある
- `concept_alias`: 代表概念に対する別名・表記ゆれの整理が主目的
- `concept_split`: 関連候補を分ける提案が主目的
- `concept_reject`: 単独概念として弱く、採用見送り候補である
- `needs_human_review`: 情報不足や曖昧さが大きく、人間判断を優先すべき

## 出力形式

`decisions[*]` は次の fields だけを返す。

- `suggestion_type`
- `representative_candidate_id`
- `merge_candidate_ids`
- `separate_candidate_ids`
- `review_notes`
- `confidence`

補足:

- `merge_candidate_ids` / `separate_candidate_ids` は空 list でもよい
- `review_notes` は string でも list でもよいが、日本語で簡潔に書く
- `confidence` は 0.0 から 1.0 の範囲にする
- `batch_id` / `input_id` / `group_id` / `status` / `source_candidate_ids` / `representative_concept_id` / `canonical_name` / `type` / `merge_candidates` / `separate_candidates` は返さなくてよい。機械処理側で補完する

## 入力

次の JSON は `AICandidateReviewInput` である。この JSON を読んで、上記形式の 1 object を返せ。

{{INPUT_JSON}}
