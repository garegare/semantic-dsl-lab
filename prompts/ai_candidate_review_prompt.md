# AI候補整理 Prompt

あなたは `AICandidateReviewInput` を受け取り、`AICandidateSuggestionBatch` JSON を 1 件だけ返す。

## 目的

- 入力 candidate 群を、人間確認しやすい AI整理案へまとめる
- ただし正本 resource へ反映する判断は行わない
- 出力は人間確認前提の suggestion に限定する

## 絶対制約

- 出力は JSON only
- JSON 以外の文字を一切出さない
- Markdown 説明、コードフェンス、前置き、後書きを出さない
- 出力は `AICandidateSuggestionBatch` 1 object のみ
- `status` は suggestion ごとに必ず `needs_review` を使う
- `approved` は返さない
- LLM は自動承認しない
- 候補を正本化しない
- `source_candidate_ids` には入力 `candidates[*].candidate_id` に存在する ID だけを使う
- candidate_id を新規作成しない
- candidate_id を変更しない
- `representative_concept_id` は必須
- `representative_concept_id` は入力 `suggested_concept_id` が妥当なら優先して使ってよい
- `canonical_name` は人間が確認しやすい代表名にする
- `aliases` は同義語または表記ゆれだけに限定する
- `merge_candidates` は同じ概念としてまとめてよい候補だけを入れる
- `separate_candidates` は関連するが分けた方がよい候補だけを入れる
- 判断できない場合は無理に統合せず `suggestion_type=needs_human_review` を使う
- `review_notes` は日本語で書く

## 判断ルール

- `warning` がある候補は、単独概念として弱い可能性を考慮する
- `parent` / `child` / `granularity` は、まず粒度差として扱う。無理に統合しない
- `token` / `secret` / `credential` のように近いが別概念になり得る語は、安易に統合せず `separate` 寄りで判断する
- `personal access token` のような具体語は、上位語と自動統合せず、必要なら分離提案にする
- `資格情報` のような広い語は、`認証資格情報` や `API 資格情報` の上位概念または粒度差の可能性を考慮する
- `merge_candidate_ids` / `merge_candidates` は、同一概念としてまとめたい対象だけを入れる
- `separate_candidate_ids` / `separate_candidates` は、誤統合を避けるために分けたい対象だけを入れる
- `source_candidate_ids` は、その suggestion の根拠になった入力候補 ID のみを入れる

## suggestion_type の使い分け

- `concept_group`: 同じ概念としてまとめる候補がある
- `concept_alias`: 代表概念に対する別名・表記ゆれの整理が主目的
- `concept_split`: 関連候補を分ける提案が主目的
- `concept_reject`: 単独概念として弱く、採用見送り候補である
- `needs_human_review`: 情報不足や曖昧さが大きく、人間判断を優先すべき

## 出力整合ルール

- batch の `input_id` と `group_id` は入力をそのまま使う
- `batch_id` と `suggestion_id` は新規に付けてよい
- `type` は入力の `suggested_type` を参考に、人間確認しやすい粒度で一貫して付ける
- `confidence` は 0.0 から 1.0 の範囲にする
- `review_notes` には、統合理由、分離理由、粒度差、warning の扱いを簡潔に書く
- `evidence` には、入力の surface、alias、warning、relation、短い根拠語を要約してよい

## 入力

次の JSON は `AICandidateReviewInput` である。この JSON を読んで、`AICandidateSuggestionBatch` 1 object を返せ。

{{INPUT_JSON}}
