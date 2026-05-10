# Requirements Specification

## 文書の目的

本書は、`semantic-dsl-lab` の要求仕様書である。
このプロジェクトが何を扱い、どのような制約のもとで自然文を構造化し、どこまでを機械処理し、どこからを人間確認に委ねるかを定義する。

本書は、将来的にこのリポジトリ自身を入力文書として `DocumentBlock` / `Fragment` / `AST` / `Rule` に分解管理する際の主要入力の一つとして扱う。

## 1. 対象と目的

本システムは、自然文の仕様文や会話文を、機械処理しやすい中間表現へ段階的に変換することを目的とする。
変換対象は最終的に `DocumentBlock`、`Fragment`、`CandidateGraph`、`AST`、`Rule`、`Link` であり、これらを通じて自然文の意味を追跡可能な形で保持しなければならない。

本システムは、LLM に全文理解を依存させる方式を本流にしてはならない。
辞書、テンプレート、profile、機械的な分割と検証を本流とし、LLM は局所補助としてのみ利用しなければならない。

## 2. 処理全体

本システムは、元文書から候補 resource の生成、人間確認、試験用 resource 化、Rule 抽出、評価、正本反映までを一つの `FullPipeline` として扱わなければならない。

`Bootstrap`、`Extract`、`Draft Evaluation` は独立した別系統ではなく、`FullPipeline` の部分実行として整合的に位置付けなければならない。

本システムの基本入力は元文書である。
既存 resource、concept seed、profile は任意の補助入力であり、元文書なしでは本流を構成しない。

## 3. 文書構造化

本システムは、入力文書を見出し、段落、表、箇条書きなどの `DocumentBlock` に正規化できなければならない。
入力形式依存の差異は `Ingestion` または抽出層で吸収し、下流本体は canonical な `DocumentBlock` を前提として処理しなければならない。

`docx`、`xlsx`、`pptx`、`pdf`、`image` などの入力 artifact は、必要に応じて抽出層で扱えなければならない。
抽出過程では traceability を失わず、下流で元文との対応を辿れる状態を維持しなければならない。

## 4. Fragment と差分追跡

本システムは、AST 生成前の分割結果として `RawFragment` と `AnalysisFragment` を区別して保持しなければならない。
`fragment_id` は downstream 参照用 ID として維持し、同一断片の改訂では `fragment_id` を変えずに `fragment_revision` や lineage 情報を更新しなければならない。

本システムは、`fragment_key` と `source_fingerprint` を使って旧新断片を再照合できなければならない。
また、`FragmentDiff` と `AstDiff` は分離して扱わなければならない。

文書差分と意味差分は同一視してはならない。
章移動、見出し変更、表現ゆれだけで AST 差分を出してはならず、object、action、condition などの意味 slot の変更を主な意味差分として扱わなければならない。

## 5. AST、Rule、Link

本システムは、AST を正準表現として扱わなければならない。
少なくとも `WHEN`、`EVENT`、`STATE`、`COUNT`、`CONSECUTIVE`、`EXCEPT`、`TARGET`、`SHALL`、`MAY`、`MUST_NOT`、`SHOULD`、`UPDATE`、`SET`、`CLEAR` を正準構造として表現できなければならない。

意味修飾句は `modifiers` として保持し、自然文の表現差異を吸収するための情報を残しつつ、個別フィールドを無制限に増殖させてはならない。

`Rule` は AST を中核に持つ保存単位でなければならない。
`Rule` は元文、DSL、confidence、review 用情報を保持できなければならない。

`Link` は `Rule` と `concept`、`result`、`DocumentBlock`、`Fragment`、`Rule` の関係を追跡するための保存データでなければならない。
AST 内 provenance と外部 `Link` は役割を分離して扱わなければならない。

本システムは、`Rule` と `Link` の source を追跡可能にし、`LinkStatus`、`confidence`、`source`、`evidence` を途中で失ってはならない。
`Rule -> Rule` link は人間確認前に `confirmed` にしてはならず、`candidate` と `needs_review` の link は `LinkReviewItem` に載せられなければならない。

## 6. Bootstrap と resource 運用

本システムは、元文書から concept、result、template、profile の draft candidate を作成できなければならない。
ただし bootstrap candidate は候補であり、正本 resource として扱ってはならない。

draft candidate を評価に使う場合は、まず temporary resource へ compile しなければならない。
temporary resource と approved resource は分離して扱わなければならない。

approved resource は人間承認後のみ更新できる。
approved resource への書き込みは dry-run を基本とし、明示的な write 指示がある場合だけ実行しなければならない。

profile rule は人間承認なしで自動適用してはならない。
`profile_improvement_candidates` は候補であり、正本 profile として扱ってはならない。
domain 固有の意味づけは Python コードへ固定的に埋め込まず、normalization、profile、resource 側へ寄せなければならない。

## 7. LLM 利用境界

本システムは、文書全体を LLM に投げる設計にしてはならない。
bootstrap のためであっても文書全体を LLM に投げてはならない。
`fallback_queue` 全件や `review_queue` 全件を一括で LLM 処理してはならない。

LLM に渡してよい情報は、候補語、短い周辺文、見出し、対象 fragment、前後の最小限の文脈など、局所 payload に限定しなければならない。

各 queue item は必ず `QueueHandlingPlan` を経由して次処理を決めなければならない。
`QueueHandlingPlan.llm_allowed=false` の item を LLM に送ってはならない。

LLM 出力は正本扱いしてはならない。
LLM runner の raw response は保存しなければならない。
LLM 出力は必ず schema validation を通さなければならない。

## 8. AI 候補整理

AI 候補整理 prompt は JSON only を守らなければならない。
`source_candidate_ids` は入力 `candidates[*].candidate_id` のみに限定しなければならない。
`review_notes` は日本語で保持しなければならない。

LLM が `approved` を返した場合でも、自動承認してはならず `needs_review` として扱わなければならない。

`split` queue は deterministic compile を標準とし、LLM に自由整理させてはならない。
`split` queue では `merge_candidate_ids` を空にし、representative と separate を機械生成しなければならない。

context、weak、risky、generic、subspan、granularity 候補は安易に merge してはならない。
自動統合を避け、必要なものは `needs_human_review` へ倒さなければならない。

manual queue は最後の避難先として最小化しなければならない。
vendor / product conflict は `product_conflict_items` へ送られ、自動 merge / split の対象にしてはならない。

## 9. 依存と実行環境

重い NLP 依存は default runtime の必須条件にしてはならない。
そのような依存は optional dependency として扱わなければならない。

本システムは、Sudachi なしでも動く heuristic backend を標準系として維持しなければならない。
NLP backend を追加または変更しても、`ParseResult` の shape を変えてはならない。

## 10. 検証と保守

本システムは、代表仕様について `元文 -> AST -> DSL -> 再生成文 -> ReviewItem` の round-trip を回帰確認できなければならない。
また、大きな end-to-end テスト一つだけに依存せず、文書構造化、fragment validation、candidate graph、pipeline、profile improvement、境界ケースなど、段階ごとの回帰確認を持たなければならない。

表由来の暫定 template は review 前提で扱い、その前提を期待値に含めなければならない。

変更後は `pytest`、`ruff`、`mypy`、dependency policy check を通さなければならない。
依存追加や fallback 方針変更時には、関連 docs を同時更新しなければならない。
`README.md` は入口専用に保ち、詳細仕様は `docs/` に集約しなければならない。

## 11. 本書と要件一覧の関係

[requirements.md](requirements.md) は、現行の実装・設計・運用ルールから抽出した要件一覧である。
本書は、その一覧を要求仕様書として読みやすい形に再構成した文書である。

今後は、本書を自然文入力として扱いながら、要件一覧、AST、Rule、Link、設計文書、実装、テストを相互に対応付けていく。
