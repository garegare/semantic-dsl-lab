# AGENTS

## このリポジトリの目的

`semantic-dsl-lab` は、低 LLM 依存で自然文を `DocumentBlock` / `Fragment` / `CandidateGraph` / `AST` / `Rule` / `Link` に変換し、人間確認を通じて辞書・テンプレート・分割プロファイルを育てる実験リポジトリ。

## 全体処理フロー

```text
source_text
→ DocumentBlock / Fragment
→ 語彙・表現の洗い出し
→ draft resource 候補
→ 人間確認
→ temporary resource
→ CandidateGraph
→ AST
→ Rule / Link
→ review / fallback
→ 評価
→ 人間承認後に approved resource へ反映
```

基本入力は元文書のみで、既存 resource や concept seed は任意の補助入力として扱う。
bootstrap / extract / draft evaluation は別物ではなく、この `FullPipeline` を前半または後半だけ切り出した部分実行として見る。

- `Bootstrap`: `FullPipeline` 前半の部分実行。`DocumentBlock / Fragment` から draft candidate を作る
- `Extract`: `FullPipeline` 後半の部分実行。既存 resource を使って `AST / Rule / Link` を抽出する
- `Draft Evaluation`: draft candidate を temporary resource に compile して extract の改善効果を比較する

draft candidate を評価に使うときも、まず temporary resource へ compile し、approved resource とは分離する。正本 resource は人間承認後のみ更新する。

## 主要ディレクトリ

- `src/semantic_dsl_lab/models`: 正準データモデル
- `src/semantic_dsl_lab/services`: 各段階の処理ロジック
- `src/semantic_dsl_lab/pipeline`: orchestration
- `src/semantic_dsl_lab/repositories`: リソース読込
- `src/semantic_dsl_lab/interfaces`: CLI などの入口
- `resources/`: concept、result、template、profile、validation の初期データ
- `tests/`: regression と境界ケースの確認
- `docs/`: 設計・運用・方針

## 守るべき設計原則

- AST を正準表現にする
- `DocumentBlock` と `Fragment` を first-class data として扱う
- `fragment_id` は downstream 参照用 ID として維持する
- `fragment_key` / `source_fingerprint` は仕様書更新時の再照合用 metadata として扱う
- 同一断片の改訂では `fragment_id` を維持し、`fragment_revision` / `lineage_id` / `previous_fragment_revision` / `previous_source_fingerprint` を更新する
- `Rule` / `Link` は source を追跡可能にする
- AST 差分は文書差分ではなく意味差分として扱う
- 章移動・見出し変更だけで AST 差分を出さない
- AST 内 provenance と外部 `Link` の役割を分ける
- Rule 間 link は人間確認前に `confirmed` にしない
- `candidate` / `needs_review` link は `LinkReviewItem` に載せる
- `LinkStatus` / `confidence` / `source` / `evidence` を途中で落とさない
- `fallback_queue` と `review_queue` は局所確認のために使う
- `fallback_queue` / `review_queue` の各 item は必ず `QueueHandlingPlan` を経由して次処理を決める
- `profile_improvement_candidates` は候補であり、正本 profile ではない
- profile rule は人間承認なしで自動適用しない
- bootstrap candidate は候補であり、正本 concept / result / template / profile ではない
- bootstrap draft compile は temporary resource を作るだけで、approved resource を更新しない
- 類似候補は自動で統合しない
- 類似候補の整理では理由と evidence を必ず残す
- 類似候補の整理結果を approved resource へ直接反映しない
- AI整理案から approved resource へ自動反映しない
- LLM出力は必ず schema validation する
- AI候補整理 prompt は JSON only を守る
- AI候補整理 prompt では、LLM に `representative_candidate_id` / `merge_candidate_ids` / `separate_candidate_ids` の判断だけを返させ、`source_candidate_ids` は機械側で組み立てる
- `split` queue を LLM に自由整理させない
- `split` queue は representative + separate を機械生成する
- `split` queue の `merge_candidate_ids` は空にする
- context / weak 候補を merge に入れない
- `split` queue の representative 選択ルールを守る
- context / weak / 動詞活用形 / 抽出ミスは manual ではなく context / suppressed へ送る
- vendor / product conflict は `product_conflict_items` へ送り、自動 merge / split しない
- manual queue は最後の避難先として最小化する
- `subspan_candidate` / `granularity_candidate` / generic warning を持つ候補は AI整理案で merge しても自動統合せず、`needs_human_review` に倒す
- `concept_alias` / `concept_group` が separate 候補を持つ場合は `concept_split` へ補正し、representative が risky なら safer candidate へ差し替える
- 文脈語の merge 抑止語彙は service に直書きせず、profile 側の `context_terms` / `suppressed_terms` / `manual_terms` / `contextual_protected_terms` で管理する
- `contextual_merge_blocklist` は既存互換のため読み込むが、新規設定では使わず deprecated 扱いに寄せる
- 手動 LLM 出力サンプルでも `approved` は使わない
- AI候補整理の `review_notes` は日本語で書かせる
- LLMが `approved` を返しても `needs_review` として扱う
- LLM runner は正本反映しない
- LLM runner の raw response を必ず保存する
- repair は構文寄せに留め、意味判断しすぎない
- LLM出力を正本扱いしない
- LLM出力は `validate-ai-suggestions` を必ず通す
- local LLM 出力は不安定なので schema validation を前提にする
- `representative_concept_id` を必須にする
- `source_candidate_ids` を必ず保持する
- `source_candidate_ids` は元 input 内だけに限定する
- `context_hints` 由来の文言を candidate_id なしで `source_candidate_ids` に入れない
- valid な suggestion でも正本反映しない
- `approved` は `needs_review` に丸める
- invalid / partial は人間確認へ回す
- 人間確認ではスキーマを変えず、`status` / fields を更新する
- `status=candidate` の draft を approved resource に反映しない
- approved resource への書き込みは dry-run を基本にし、明示 write のときだけ実行する
- bootstrap / extract を別系統として固定せず、`FullPipeline` の部分実行として整合させる
- 入力の基本は元文書のみとし、seed を必須入力にしない
- bootstrap の語彙候補をコードに直書きし続けない
- 技術文書固有語を base heuristic に過剰に直書きしない
- domain 固有の意味づけは normalization / profile / resource に寄せる
- 重い NLP 依存は default runtime に入れず、optional dependency として扱う
- Sudachi なしでも動く heuristic backend を標準系として育てる
- NLP 依存を bootstrap / extract の必須条件にしない
- NLP backend を追加・変更しても `ParseResult` の shape を変えない

## 実装時の禁止事項

- 文書全体を LLM に投げる設計にしない
- `fallback_queue` 全件を LLM 処理しない
- `review_queue` 全件を LLM 処理しない
- profile rule を自動適用する処理を入れない
- `profile_improvement_candidates` を正本 profile として扱わない
- bootstrap draft を approved resource へ自動反映しない
- warning を削除理由として自動適用しない
- `include-candidates` は検証専用であり、candidate の自動承認や正本反映を意味しない
- domain 固有 seed は `resources/bootstrap/seeds/` に追加する
- 依存を `pyproject.toml` に追加したら lock / audit / policy 更新を省略しない
- docs と実装の責務説明を乖離させない
- README.md に詳細仕様を増やし続けない

## error_label の扱い

`error_label` は必ず次の handling に振り分ける。

- 機械処理
- 人間確認
- LLM 補助
- profile 改善候補
- 辞書改善候補
- template 改善候補
- bootstrap draft candidate

特に次のルールを守る。

- 文書全体を LLM に投げない
- bootstrap のためにも文書全体を LLM に投げない
- bootstrap 語彙候補向けの LLM 補助を入れる場合も、候補語・短い周辺文・見出し程度の局所 payload に限定する
- `fallback_queue` 全件を LLM 処理しない
- `review_queue` 全件を LLM 処理しない
- `error_label` ごとに「機械処理 / 人間確認 / LLM 補助」を分ける
- `QueueHandlingPlan.llm_allowed=false` の item を LLM に投げない
- unknown label は `human_review` に倒す
- profile rule は人間承認なしで自動適用しない
- `profile_improvement_candidates` は候補であり、正本 profile ではない
- bootstrap candidate は人間承認前提の draft として扱う
- generated profile draft は AI/機械生成候補であり、人が削る前提で扱う
- document profile は本解析用の人確認済み profile として扱う
- AI候補整理の出力は JSON only に限定し、Markdown やコードフェンスを混ぜさせない
- AI候補整理の `source_candidate_ids` は入力 `candidates[*].candidate_id` のみに限定する
- AI候補整理の `review_notes` は日本語で残し、判断理由を evidence と切り分ける
- 類似候補の機械判定は AI補助・人間確認の前段であり、自動統合や正本更新を行わない
- generated temporary resource は approved resource と区別し、検証後に明示的な人間判断なしで正本扱いしない
- candidate の role / score / warning は evidence を残したまま downstream に渡す
- AST / Rule / Link は source を追跡可能にする
- AST 内 provenance と外部 `Link` は役割を分ける
- Rule 間 link は人間確認前に `confirmed` にしない
- `candidate` / `needs_review` link は `LinkReviewItem` に載せる
- `LinkStatus` / `confidence` / `source` / `evidence` を途中で落とさない
- 依存追加時は lock / audit / dependency policy を更新する
- 重い NLP 依存は default runtime に入れず、optional dependency として扱う
- 変更後は `pytest` / `ruff` / `mypy` を通す

## テスト・静的解析

```bash
python3 -m pytest -q
python3 -m ruff check .
python3 -m mypy src tests
python scripts/check_dependency_policy.py
```

## LLM トークン節約方針

- レビュー・実装ともに diff 優先
- ファイル全体は、変更箇所の関数と直接の呼び出し元だけ読む
- 再レビューは前回指摘と今回差分だけを見る
- ビルド成果物、ロックファイル、ログ、自動生成ファイルはコンテキストに含めない
- 文脈が足りないときだけ局所的に追加で読む
- 文書全体や全 fragment を一括で扱う前提にしない
- 元文書のみで回る本流を優先し、seed や既存 resource は必要時だけ補助入力として足す

## 変更時に更新すべき docs

- `docs/architecture.md`
- `docs/document-block-and-fragment.md`
- `docs/traceability-and-links.md`
- `docs/llm-fallback-policy.md`
- `docs/validation-strategy.md`
- `docs/dependency-management.md`
- `docs/roadmap.md`

## 補足

- `README.md` は入口専用に保つ
- 詳細仕様は `docs/` に寄せる
- 新しい依存や fallback 方針の変更が入ったら、関連 docs も同時に更新する
- Profile運用は `bootstrap-profile` で generated draft を作成し、人が削った後に document profile へ反映する。再利用する語だけ `promote-profile-terms` で domain profile へ昇格する
- base profile は汎用構造ルールだけを置き、domain/base を AI が直接更新しない
- Profile 種別は `base=全文書共通で用語リストは原則置かない`、`domain=複数文書で再利用できるドメイン語・ルール`、`document=特定文書の approved profile`、`generated=AI/機械生成 draft` として扱う
