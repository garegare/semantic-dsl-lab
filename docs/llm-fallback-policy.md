# LLM Fallback Policy

## QueueHandlingPlan 前提

`fallback_queue` / `review_queue` の各 item は、そのまま処理せず必ず `QueueHandlingPlan` を経由する。

`ExtractionResult.llm_assist_payloads` は、LLM 補助に渡してよい最小 payload だけを保持する。

`QueueHandlingPlan` は `error_label` / `reason` ごとに次の処理先を決める。

- `machine`
- `human_review`
- `llm_assist`
- `profile_improvement`
- `dictionary_improvement`
- `template_improvement`

unknown label は安全側で `human_review` に倒す。

bootstrap は別系統の前段 pipeline とし、まず機械候補生成を使う。LLM は bootstrap candidate の説明補助や未知語の補助に限定する。

## LLM に投げる対象

LLM は補助に限定する。

- 未知語の候補提案
- 既存概念との同義・別概念の判断補助
- merge queue の同義・表記ゆれ整理
- テンプレート候補の提案
- `unresolved` の抽出補助
- `generated document_profile draft` の改善候補提案
- 低 confidence 断片の局所補助
- bootstrap candidate の説明補助

## LLM に投げない対象

- 文書全体
- 全 fragment
- bootstrap 用 source 全文
- split queue の自由整理
- 承認済みデータの自動上書き
- domain/base の正本 profile の自動変更
- 人間承認なしの概念マージ
- 人間承認なしのテンプレート追加

## error_label ごとの扱い

初期マッピングは次の通り。

- `machine`
  - `low_confidence_review`
  - `missing_heading_context`
- `human_review`
  - `needs_previous_reference`
  - `needs_similarity_reference`
  - `ambiguous_note_scope`
  - `experimental_table_template`
  - `experimental_template_requires_review`
- `llm_assist`
  - `unknown_concept`
  - `ambiguous_concept`
  - `no_template_match`
  - `missing_binding:*`
  - `ast_build_failed`
- `profile_improvement`
  - `condition clause remained unsplit`
  - `unresolved_exception_scope`
  - `missing_list_parent_context`
  - `missing_table_header_context`
- `dictionary_improvement`
  - `unresolved_concept`
  - `unknown_term`
- `template_improvement`
  - `no_template_match`
  - `missing_binding:*`
  - `unsupported_rule_pattern`

同じ item に複数 policy が当たる場合は、最も重い handling を採用する。

`llm_allowed=false` の item は LLM に投げない。
queue item を直接 LLM に渡さない。
LLM 補助は `queue_handling_plans` と `llm_assist_payloads` を経由する。

## fallback_queue 全件処理禁止

`fallback_queue` は「未処理の保留一覧」であって、一括 LLM 処理の入力ではない。

1 件ごとに原因を確認し、必要な最小範囲だけ追加解析する。

## 文書全体を LLM に投げない

全文を LLM に投げる設計にすると、既知の辞書・profile・validation を迂回しやすくなる。

このリポジトリでは、局所失敗の原因を `DocumentBlock` / `Fragment` / `ParseTrace` で追い、LLM は局所補助にとどめる。

## LLM に渡すもの / 渡さないもの

`LlmAssistPayload` に含めてよいのは次だけに限定する。

- 対象 `analysis_fragment`
- `source_text`
- `heading_path`
- 前後 fragment を最大 1 件ずつ
- `error_labels`
- 最小限の `candidate_slots`

次は渡さない。

- 文書全体
- 全 fragment
- `ParseTrace` 全文
- queue 全件

LLM 補助の結果も自動適用しない。人間承認前提で扱う。

bootstrap candidate も同様で、`shared_resources/profiles/generated/*.draft.json` を含む draft JSON へ出すだけに留める。

## contextual_merge_blocklist の互換扱い

`contextual_merge_blocklist` は既存互換のため読み込みを続けるが、新規設定では使わない。

- effective profile では `context_terms` / `suppressed_terms` / `manual_terms` / `contextual_protected_terms` と合わせて merge 抑止語彙へ畳み込む
- 新規 profile では `contextual_merge_blocklist` ではなく term category を使う
- 将来的には deprecated field として段階的に縮退させる
