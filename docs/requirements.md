# Requirements

## 位置付け

この文書は、`semantic-dsl-lab` の現行実装・設計文書・運用ルールから起こした要件リストである。

ここでの要件は、将来的に `DocumentBlock` / `Fragment` / `AST` / `Rule` へ分解管理するための元リストとして扱う。
まだ正規化前の一覧なので、設計説明や運用方針が混ざる箇所は今後の要件分解で整理する前提とする。

要求仕様書として読むための再構成版は [requirements-specification.md](requirements-specification.md) を参照する。

## 要件リスト

### 目的と本流

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-001 | 目的 | システムは、自然文の仕様文や会話文を `DocumentBlock` / `Fragment` / `CandidateGraph` / `AST` / `Rule` / `Link` に段階的に変換できなければならない。 |
| REQ-002 | 目的 | システムは、LLM に全文理解を依存させず、機械的な構造化を本流として扱わなければならない。 |
| REQ-003 | フロー | システムは、元文書から候補 resource の生成・人間確認・試験用 resource 化・Rule 抽出・評価・正本反映までを一つの `FullPipeline` として扱わなければならない。 |
| REQ-004 | フロー | システムは、`Bootstrap`、`Extract`、`Draft Evaluation` を `FullPipeline` の部分実行として整合的に扱わなければならない。 |
| REQ-005 | 入力 | システムは、基本入力を元文書とし、既存 resource や concept seed を任意の補助入力として扱わなければならない。 |

### 文書構造化と断片化

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-006 | 構造化 | システムは、入力文書を見出し・段落・表・箇条書きなどの `DocumentBlock` に正規化できなければならない。 |
| REQ-007 | 構造化 | システムは、入力形式依存の差分を `Ingestion` / 抽出層で吸収し、下流では canonical な `DocumentBlock` を扱わなければならない。 |
| REQ-008 | 構造化 | システムは、`docx` / `xlsx` / `pptx` / `pdf` / `image` など入力 artifact ごとの差を抽出層で扱えなければならない。 |
| REQ-009 | 断片化 | システムは、AST 生成前の分割結果として `RawFragment` と `AnalysisFragment` を区別して保持しなければならない。 |
| REQ-010 | 断片化 | システムは、`fragment_id` を downstream 参照用 ID として維持しなければならない。 |
| REQ-011 | 差分 | システムは、同一断片の改訂時に `fragment_id` を維持しつつ `fragment_revision` / lineage metadata を更新できなければならない。 |
| REQ-012 | 差分 | システムは、`fragment_key` / `source_fingerprint` を使って旧新断片を再照合できなければならない。 |

### AST・Rule・Link

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-013 | AST | システムは、AST を正準表現として扱わなければならない。 |
| REQ-014 | AST | システムは、`WHEN / EVENT / STATE / COUNT / CONSECUTIVE / EXCEPT / TARGET / SHALL / MAY / MUST_NOT / SHOULD / UPDATE / SET / CLEAR` を正準構造として表現できなければならない。 |
| REQ-015 | AST | システムは、意味修飾句を `modifiers` として保持し、個別フィールドへ無制限に増殖させてはならない。 |
| REQ-016 | Rule | システムは、`Rule` を AST を中核に持つ保存単位として扱い、元文・DSL・confidence・review 用情報を保持できなければならない。 |
| REQ-017 | Link | システムは、`Link` により `Rule` と `concept` / `result` / `DocumentBlock` / `Fragment` / `Rule` の関係を追跡できなければならない。 |
| REQ-018 | provenance | システムは、AST 内 provenance と外部 `Link` の役割を分離して扱わなければならない。 |
| REQ-019 | traceability | システムは、`Rule` / `Link` の source を追跡可能にしなければならない。 |
| REQ-020 | traceability | システムは、`LinkStatus` / `confidence` / `source` / `evidence` を途中で落としてはならない。 |
| REQ-021 | review | システムは、`Rule -> Rule` link を人間確認前に `confirmed` にしてはならない。 |
| REQ-022 | review | システムは、`candidate` / `needs_review` link を `LinkReviewItem` に載せられなければならない。 |

### 差分と意味比較

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-023 | 差分 | システムは、`FragmentDiff` と `AstDiff` を分離して扱わなければならない。 |
| REQ-024 | 差分 | システムは、AST 差分を文書差分ではなく意味差分として扱わなければならない。 |
| REQ-025 | 差分 | システムは、章移動・見出し変更だけで AST 差分を出してはならない。 |
| REQ-026 | 差分 | システムは、object / action / condition など意味 slot の変更を主な意味差分として扱わなければならない。 |

### Bootstrap と resource 運用

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-027 | bootstrap | システムは、元文書から concept / result / template / profile の draft candidate を作成できなければならない。 |
| REQ-028 | bootstrap | システムは、bootstrap candidate を候補として扱い、正本 resource として扱ってはならない。 |
| REQ-029 | compile | システムは、draft candidate を評価に使う前に temporary resource へ compile しなければならない。 |
| REQ-030 | compile | システムは、temporary resource と approved resource を分離して扱わなければならない。 |
| REQ-031 | apply | システムは、人間承認後のみ approved resource を更新できなければならない。 |
| REQ-032 | apply | システムは、approved resource への書き込みを dry-run 基本とし、明示 write のときだけ実行しなければならない。 |
| REQ-033 | profile | システムは、profile rule を人間承認なしで自動適用してはならない。 |
| REQ-034 | profile | システムは、`profile_improvement_candidates` を候補として扱い、正本 profile として扱ってはならない。 |
| REQ-035 | resource | システムは、domain 固有の意味づけを Python コード直書きではなく normalization / profile / resource 側へ寄せなければならない。 |

### LLM 利用境界

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-036 | LLM 制約 | システムは、文書全体を LLM に投げる設計にしてはならない。 |
| REQ-037 | LLM 制約 | システムは、bootstrap のためであっても文書全体を LLM に投げてはならない。 |
| REQ-038 | LLM 制約 | システムは、LLM 補助 payload を候補語・短い周辺文・見出し程度の局所情報に限定しなければならない。 |
| REQ-039 | LLM 制約 | システムは、`fallback_queue` 全件を LLM 処理してはならない。 |
| REQ-040 | LLM 制約 | システムは、`review_queue` 全件を LLM 処理してはならない。 |
| REQ-041 | queue | システムは、各 queue item を `QueueHandlingPlan` を経由して次処理へ振り分けなければならない。 |
| REQ-042 | queue | システムは、`QueueHandlingPlan.llm_allowed=false` の item を LLM に送ってはならない。 |
| REQ-043 | LLM 出力 | システムは、LLM 出力を正本扱いしてはならない。 |
| REQ-044 | LLM 出力 | システムは、LLM runner の raw response を保存しなければならない。 |
| REQ-045 | validation | システムは、LLM 出力を必ず schema validation に通さなければならない。 |

### AI 候補整理

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-046 | AI review | システムは、AI 候補整理 prompt を JSON only に制限しなければならない。 |
| REQ-047 | AI review | システムは、AI 候補整理で `source_candidate_ids` を入力 `candidates[*].candidate_id` のみに限定しなければならない。 |
| REQ-048 | AI review | システムは、AI 候補整理の `review_notes` を日本語で保持しなければならない。 |
| REQ-049 | AI review | システムは、LLM が `approved` を返しても `needs_review` として扱わなければならない。 |
| REQ-050 | split queue | システムは、`split` queue を deterministic compile の標準対象とし、LLM に自由整理させてはならない。 |
| REQ-051 | split queue | システムは、`split` queue で `merge_candidate_ids` を空にし、representative と separate を機械生成しなければならない。 |
| REQ-052 | merge guard | システムは、context / weak 候補を merge に入れてはならない。 |
| REQ-053 | human review | システムは、risky / generic / subspan / granularity 候補の自動統合を行わず、`needs_human_review` へ倒さなければならない。 |

### profile と候補整理運用

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-054 | profile | システムは、文脈語の merge 抑止語彙を service 直書きではなく profile 側設定で管理しなければならない。 |
| REQ-055 | profile | システムは、`contextual_merge_blocklist` を既存互換として読み込めても、新規設定では deprecated 扱いへ寄せなければならない。 |
| REQ-056 | manual queue | システムは、manual queue を最後の避難先として最小化しなければならない。 |
| REQ-057 | conflict | システムは、vendor / product conflict を `product_conflict_items` へ送り、自動 merge / split してはならない。 |

### 依存と実行環境

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-058 | 依存 | システムは、重い NLP 依存を default runtime の必須条件にしてはならない。 |
| REQ-059 | 依存 | システムは、重い NLP 依存を optional dependency として扱わなければならない。 |
| REQ-060 | 実装 | システムは、Sudachi なしでも動く heuristic backend を標準系として維持・改善しなければならない。 |
| REQ-061 | 互換 | システムは、NLP backend を追加・変更しても `ParseResult` の shape を変えてはならない。 |

### 検証と保守

| ID | 種別 | 要件 |
| --- | --- | --- |
| REQ-062 | validation | システムは、代表仕様について `元文 -> AST -> DSL -> 再生成文 -> ReviewItem` の round-trip を回帰確認できなければならない。 |
| REQ-063 | validation | システムは、大きな end-to-end テスト一つに依存せず、段階ごとの回帰確認を持たなければならない。 |
| REQ-064 | validation | システムは、表由来の暫定 template を review 前提で扱い、その前提を期待値に含めなければならない。 |
| REQ-065 | 品質 | システムは、変更後に `pytest` / `ruff` / `mypy` / dependency policy check を通さなければならない。 |
| REQ-066 | docs | システムは、依存追加や fallback 方針変更時に関連 docs を同時更新しなければならない。 |
| REQ-067 | docs | システムは、`README.md` を入口専用に保ち、詳細仕様を `docs/` に寄せなければならない。 |

## 主要な要件ソース

- `README.md`
- `AGENTS.md`
- `docs/architecture.md`
- `docs/document-block-and-fragment.md`
- `docs/traceability-and-links.md`
- `docs/llm-fallback-policy.md`
- `docs/validation-strategy.md`
- `docs/dependency-management.md`
- `docs/roadmap.md`

## 次の分解候補

- 要件を `機能要件` / `制約要件` / `追跡要件` / `運用要件` / `検証要件` に再編する
- 各要件に根拠箇所への source link を付ける
- 各要件に実装対応箇所とテスト対応箇所を link する
- 要件一覧そのものを pipeline に入力し、`Fragment` / `AST` / `Rule` として再構造化する
