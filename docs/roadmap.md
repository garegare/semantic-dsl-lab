# Roadmap

## FullPipeline の現状

凡例は次の通り。

- ☆: 実装済み・ほぼ完成
- ★: 実装はあるが途中
- △: 未実装

```text
☆ 元文書
→ ☆ 文書構造化
→ ☆ フラグメント化
→ ★ 語彙・表現の洗い出し
→ ★ AIによる候補整理
→ ★ リソース候補の作成
→ ★ 人間確認
→ ☆ 試験用リソース化
→ ☆ Rule抽出
→ ☆ 評価
→ ★ 正本リソースへ反映
```

このリポジトリでは、bootstrap / extract / draft evaluation を別系統ではなく `FullPipeline` の部分実行として扱う。

- `Bootstrap`: 前半だけを実行し、語彙 / 文型 / profile 候補を作る
- `Extract`: 後半だけを実行し、既存 resource を使って Rule 抽出を行う
- `Draft Evaluation`: 候補 resource を temporary resource に compile して extract の改善効果を比較する
- `Concept seed`: 任意の補助入力であり、基本入力は元文書のみ

## AST / Rule 基盤

AST ノード単位で provenance を保ちつつ、代表仕様で `AST -> DSL -> 再生成文 -> ReviewItem` が安定するところまで先に固める。

差分解析基盤としては、仕様書更新時に `FragmentDiff` と `AstDiff` を分離し、章移動・見出し変更・文言ゆれと意味変更を別判定できる状態を次の基準とする。

- `source_fingerprint` 一致なら文書上の移動として扱える
- `fragment_key` で旧新断片を再照合できる
- 同一断片の改訂では `fragment_id` を維持し、`fragment_revision` だけ上げる
- `ast_key` 一致なら AST 差分なしとして扱える
- 章移動だけでは AST 差分を出さない
- object / action / condition などの slot 変更だけを意味差分として出す

優先対象は次の通り。

- `WHEN / EVENT / STATE / COUNT / CONSECUTIVE`
- `SHALL / MAY / MUST_NOT / SHOULD`
- `EXCEPT / TARGET`
- `UPDATE / SET / CLEAR`

表由来の意味解釈はまだ限定的に進める。特に `T009` は暫定 template とし、row / column / cell の複合意味が未解決な間は review 前提を維持する。

現状評価は ☆。

## AST quality analyzer

生成済み AST を使って、仕様ドキュメントの十分性・考慮漏れ・矛盾候補・AST 化失敗箇所を後段診断できる状態を次の基準とする。

- `ast_coverage_summary.json` で fragment coverage と manual item 数を出せる
- `ast_coverage_matrix.json` で target / action / obligation / modifier の偏りを見られる
- gap / consistency / unresolved concept / unparsed fragment を別 JSON で出せる
- `analyze-ast-quality` CLI は `Rule[]` と `AstNode[]` の両方を読める
- finding は recommendation と fragment / ast 参照を保持する

現状評価は ☆ 寄りの ★。rule-based analyzer と CLI は入ったが、role 階層や domain ごとの高度な gap 判定は今後の拡張対象とする。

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

現状評価は ☆ 寄りの ★。MVP は揃っているが、活用範囲の拡張が残る。

## fallback 処理

文書全体を LLM に投げず、`fallback_queue` の原因を見て局所的に再解析する。

現状評価は ☆。`QueueHandlingPlan` と局所 payload 方針は入っているが、運用粒度の調整は継続する。

## resource bootstrap

既定 resource がドメインに合わず `Rule` が 0 件になるケースに備え、`FullPipeline` 前半として実文から draft resource を起こす前段を整備する。

- `DocumentBlock` / `Fragment` の機械構造化を再利用する
- concept / result / template / profile は candidate として出す
- approved resource は自動更新しない
- bootstrap draft は `BootstrapDraftCompiler` で temporary resource に compile してから extract 改善効果を比較する
- `include-candidates` は検証専用で、candidate を temporary resource に混ぜても正本反映とはみなさない
- 人間確認後にだけ正本へ反映する
- domain 追加時は Python コードへ固定語彙を足すのではなく、必要に応じて `shared_shared_resources/bootstrap/seeds/` に seed JSON を追加する

現状評価は ★。`ResourceBootstrapPipeline` と `BootstrapDraftCompiler` に加え、`review_priority`、heading evidence、warning、`apply-approved` による approved candidate の反映導線が入った。
heuristic ParseService の述語正規化・複合名詞 chunk・助詞パターン shallow role により、Sudachi なしでも「語彙・表現の洗い出し」を ☆ 寄りへ進める。
seed なし bootstrap では、`Xに Yする` / `Xは対象外` / `Xから Yする` / `Xへ Yする` / `Xとして Yする` の shallow role、heading 活用、不自然な組み合わせ warning を追加済み。
長い heading 候補の低優先化、弱い単独文脈語の低優先化、部分候補への `parent_candidate_id` / `candidate_relation` 付与も入り、人間確認前の一覧を見やすくしている。
profile は `base / domain / document / generated` の層へ分離し、`EffectiveProfileService` が add/remove 差分を解決する。AI/機械はまず `generated` draft を作り、domain/base を直接更新しない。
`bootstrap-profile`、`validate-profiles`、`promote-profile-terms` を追加し、generated draft 作成、profile validation、document から domain への term 昇格を CLI で回せるようにした。
generated draft は検証用の候補であり、documents 側の人確認済み profile と役割を分ける。domain/base を AI が直接更新しない運用を維持する。
運用は `bootstrap-profile -> generated draft 人手整理 -> documents 反映 -> promote-profile-terms -> apply-approved --write` を基本導線とする。
さらに「候補類似度・名寄せ候補生成」を機械判定層として追加し、`CandidateSimilarityService` が `same/alias/parent-child/subspan/granularity/related/review` を evidence 付きで返すようになった。これは最終系にかなり近い整理層だが、自動統合や approved resource 更新は行わず、AI補助と人間確認の前段に留める。
加えて、similarity group 単位の `AICandidateReviewInput` 生成、`AICandidateSuggestion` / `AICandidateSuggestionBatch` スキーマ、schema validation 前提の suggestion validator を追加し、LLM runner を差し替え可能な入出力 JSON までを先に固める。さらに queue 分離として `merge/split/context/manual` を導入し、`ai_merge_review_inputs.json` / `ai_split_review_inputs.json` / `ai_context_review_items.json` / `ai_manual_review_items.json` / `ai_review_queue_summary.json` を出し分ける。
さらに AI候補整理 prompt template、サンプル input / suggestion、手動LLM実行フローを追加し、`validate-ai-suggestions` を通す運用を明文化する。runner は default で `merge` のみ流し、`split` は deterministic compile を標準とし、`context/manual` は明示指定時のみ扱う。
今回のスコープには LLM API 呼び出しは含めず、次工程で local runner / external runner を接続できる状態を目指す。runner 自体は未実装のまま維持する。
一方で、人間確認結果の編集反映や候補統合の運用は継続する。
加えて、`analysis-session` CLI を追加し、`sessions/<session-id>/` への file-based session persistence、startup selector、file/directory からの新規 session 作成、resume / inspect / rebuild / delete、stable one-character review screen を CLI 上で回せるようにした。session decision は `local_concept_id` 優先で永続化し、candidate 連番の再採番が起きても rebuild 後に復元しやすくしている。review 画面の `source_text_preview_split` は parse token ではなく source text の表示専用簡易分割として扱う。これで bootstrap review の手動導線を複数コマンド往復なしで扱える。あわせて session config は `ResolvedResourceBundle` と `input_overrides` を保持する形へ寄せ、`normalization_dir` と concept registry を含む resource 文脈を保存する。`input_overrides` は「その起動で明示された CLI override」の snapshot として扱い、完全な履歴監査ログにはしない。rebuild は保存済み bundle を再利用しつつ、session 起動時に明示された CLI override があればそれだけを再解決にかける。

## Concept Registry 運用

複数文書横断で concept を育てるため、concept 辞書とは別に Concept Registry を進める。

- approved / edited suggestion から `RegistryPatch` を生成する
- patch validation を通したものだけ registry に適用する
- 新文書の `ConceptCandidate` と extraction slot は `ConceptRegistryResolver` で既存 approved concept_id へ寄せる
- AST 生成では registry で解決した approved concept_id を優先し、未解決だけ document-local concept に残す

現状評価は ☆ 寄りの ★。patch 生成 / validate / apply / resolve / AST 優先に加え、`concept_split` の separate concept + relation 生成、product conflict の `not_alias` / `merge_block` patch 生成、resolver の merge guard、deprecated concept 利用 warning まで入った。残るのは relation の高度化や review UX 拡張のような運用改善寄りの論点で、Issue #9 の MVP 完了条件は満たしている。

## Improvement review / patch

診断結果や仕様知識 suggestion を直接自動修正せず、`Review -> Decision -> Patch -> Apply -> Re-run` の共通導線で回す。

- `build-improvement-review` で `AstQualityReport` / `SpecKnowledgeNode` から `ImprovementReviewItem` を作る
- `generate-improvement-patches` で `ReviewDecision` から `ImprovementPatch` を作る
- `validate-improvement-patches` / `apply-improvement-patches` で `concept_registry` / `spec_knowledge` / `quality_policy` / `template` / `profile` / `issue` へ dry-run 既定で反映する
- `AstQualityPolicy` に suppression を残し、再診断後の finding 減少を summary で確認する
- `--history-file` を指定した apply では `ImprovementHistoryEntry` を append し、patch ごとの apply / skip / validation_error を監査ログとして残す
- `apply-improvement-patches` は action / outcome 別 summary を出し、`--ast-file` / `--fragments-file` があれば apply 後 rerun を自動実行して report JSON を更新する

現状評価は ★。`missing_glossary` / `missing_rationale` / glossary subject candidate / contradiction の基本導線に加えて、template / profile / issue 反映、file-based history、apply 後 rerun まで入った。残る継続課題は review UI、history の閲覧体験、外部 issue tracker 連携の厚み付け。

## profile_improvement_candidates

`profile_improvement_candidates` は候補であり、正本 profile ではない。

採用の流れは次の通り。

- validation で候補を集める
- review で妥当性を確認する
- 人間承認を通す
- profile へ反映する

現状評価は ★。候補化はあるが、採否反映フローの詰めが残る。

## profile rule の採用フロー

profile rule は自動適用しない。

候補提案と正本 profile の境界を保ったまま、検証済みのものだけを次段へ進める。

現状評価は ★。方針は固定されており、承認後は `status=approved` の candidate だけを dry-run 既定で機械反映できる。
自動承認はしない。

## 次に埋めるべき箇所

優先順は次の通り。

1. `★ 語彙・表現の洗い出し` を「元文書のみ」で動くようにする
2. `★ AIによる候補整理` として bootstrap 語彙候補向けの prompt template と手動LLM実行フローを整え、runner 追加前でも validator 前提で検証できる状態にする
3. LLM API 呼び出し、local runner、external runner は次工程で追加する
4. `★ 候補類似度・名寄せ候補生成` は機械判定層として最終系に近いので、以後は rule 追加より review UX と AI入力整形を優先する
5. `★ 人間確認` の後段として `BootstrapReviewItem` の承認 / 修正 / 却下結果を draft candidate に反映する
6. approved apply の conflict 解消や編集フローを整え、review から正本反映までを滑らかにする

これらを埋めると、`FullPipeline` は「元文書のみを基本入力にしつつ、候補生成から評価までを閉じた形で回せる」状態に近づく。
