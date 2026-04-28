# Roadmap

## 今後の作業順

1. AST / Rule 基盤を固める
2. Link stage1 / stage2 を分ける
3. Link review / query の活用範囲を広げる
4. fallback 処理を断片単位で精密化する
5. profile 改善候補の採否フローを固める
6. resource bootstrap を実文評価フローへ組み込む
7. ValidationSet を増やして regression を強化する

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

MVP としては次まで入った状態を完了に近い基盤とみなす。

- stage1 confirmed link を生成できる
- stage2 candidate / needs_review link を生成できる
- `LinkReviewItem` へ載せて approve / reject できる
- confirmed link を `LinkQueryService` から参照できる

次段の主題は 2 つある。

- `review_queue` / `fallback_queue` と link review の運用境界を整理する
- link を使った後段検索や補助判断を広げる

## fallback 処理

文書全体を LLM に投げず、`fallback_queue` の原因を見て局所的に再解析する。

## resource bootstrap

既定 resource がドメインに合わず `Rule` が 0 件になるケースに備え、実文から draft resource を起こす前段を整備する。

- `DocumentBlock` / `Fragment` の機械構造化を再利用する
- concept / result / template / profile は candidate として出す
- approved resource は自動更新しない
- bootstrap draft は `BootstrapDraftCompiler` で temporary resource に compile してから extract 改善効果を比較する
- `include-candidates` は検証専用で、candidate を temporary resource に混ぜても正本反映とはみなさない
- 人間確認後にだけ正本へ反映する
- domain 追加時は Python コードへ固定語彙を足すのではなく、`resources/bootstrap/seeds/` に seed JSON を追加する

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
