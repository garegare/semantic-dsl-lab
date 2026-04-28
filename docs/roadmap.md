# Roadmap

## 今後の作業順

1. AST / Rule 基盤を固める
2. Link stage1 / stage2 を分ける
3. fallback 処理を断片単位で精密化する
4. profile 改善候補の採否フローを固める
5. ValidationSet を増やして regression を強化する

## AST / Rule 基盤

AST ノード単位で provenance を保ちつつ、代表仕様で `AST -> DSL -> 再生成文 -> ReviewItem` が安定するところまで先に固める。

優先対象は次の通り。

- `WHEN / EVENT / STATE / COUNT / CONSECUTIVE`
- `SHALL / MAY / MUST_NOT / SHOULD`
- `EXCEPT / TARGET`
- `UPDATE / SET / CLEAR`

表由来の意味解釈はまだ限定的に進める。特に `T009` は暫定 template とし、row / column / cell の複合意味が未解決な間は review 前提を維持する。

## Link stage1 / stage2

stage1 は AST と fragment の局所 link、stage2 は rule 横断の集約 link という分け方で整理する。

## fallback 処理

文書全体を LLM に投げず、`fallback_queue` の原因を見て局所的に再解析する。

## profile_improvement_candidates

`profile_improvement_candidates` は候補であり、正本 profile ではない。

採用の流れは次の通り。

- validation で候補を集める
- review で妥当性を確認する
- 人間承認を通す
- profile へ反映する

## profile rule の採用フロー

profile rule は自動適用しない。

候補提案と正本 profile の境界を保ったまま、検証済みのものだけを次段へ進める。
