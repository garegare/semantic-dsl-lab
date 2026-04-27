# LLM Fallback Policy

## LLM に投げる対象

LLM は補助に限定する。

- 未知語の候補提案
- 既存概念との同義・別概念の判断補助
- テンプレート候補の提案
- `unresolved` の抽出補助
- `document_profile` の改善候補提案
- 低 confidence 断片の局所補助

## LLM に投げない対象

- 文書全体
- 全 fragment
- 承認済みデータの自動上書き
- 正本 profile の自動変更
- 人間承認なしの概念マージ
- 人間承認なしのテンプレート追加

## error_label ごとの扱い

`error_label` ごとに、次の 3 区分へ分ける。

- 機械処理
- 人間確認
- LLM 補助

`needs_context` や `warning_issues` は、そのまま LLM に流すのではなく、まず人間確認に載せる。LLM はあくまで不足情報の補助生成に限定する。

## fallback_queue 全件処理禁止

`fallback_queue` は「未処理の保留一覧」であって、一括 LLM 処理の入力ではない。

1 件ごとに原因を確認し、必要な最小範囲だけ追加解析する。

## 文書全体を LLM に投げない

全文を LLM に投げる設計にすると、既知の辞書・profile・validation を迂回しやすくなる。

このリポジトリでは、局所失敗の原因を `DocumentBlock` / `Fragment` / `ParseTrace` で追い、LLM は局所補助にとどめる。

