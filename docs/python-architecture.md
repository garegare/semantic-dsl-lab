# Python Architecture

## 方針

初期実装は Python で進める。

理由:

- 日本語処理、辞書調整、テンプレート試行錯誤の速度を優先したい
- MVPではルール抽出の探索コストが高く、変更頻度も高い
- `Pydantic` によりASTや周辺モデルを比較的堅く管理できる
- 将来 Rust core に移す場合も、先に責務境界を切っておけば移行しやすい

この設計書では、Pythonで実装する際のモジュール分割を先に固定する。

## 目的

以下を満たす構成を最初から目指す。

- MVPを素早く作れる
- [architecture.md](architecture.md) にある `Fragment` / `Rule` / `ParseTrace` / `ValidationSet` を素直に表現できる
- 1ファイル肥大化を避け、責務ごとに差し替えしやすい
- NLP実験コードと正準モデルを分離できる
- 将来の Rust 移植対象を見分けやすい

## 設計原則

- 正準データは `models/` に閉じ込める
- 解析処理は `pipeline/` と `services/` に分ける
- 辞書、テンプレート、profile は `resources/` と `repositories/` で扱う
- UIやCLIは `interfaces/` に閉じ込める
- 依存方向は外側から内側へ一方向にする
- [architecture.md](architecture.md) にある AST ノード型を `Pydantic` で固定する

## コメント方針

- 実装コメントは日本語で短く書く
- 各クラスには「そのクラスが何を担当するか」を1行の docstring で付ける
- 関数には「何を返すか」「どの段階の処理か」が分かる短い説明を付ける
- 処理中コメントは、分岐意図や後段との関係が読み取りにくい箇所だけに絞る
- 自明な代入や逐語的な説明は書かない

## 推奨ディレクトリ構成

```text
semantic_dsl_lab/
  pyproject.toml
  docs/
    python-architecture.md
  src/
    semantic_dsl_lab/
      __init__.py
      config.py
      models/
        __init__.py
        concept.py
        result_type.py
        fragment.py
        candidate_graph.py
        ast.py
        rule.py
        link.py
        review.py
        trace.py
        profile.py
        template.py
        validation.py
      repositories/
        __init__.py
        concept_repository.py
        result_repository.py
        template_repository.py
        profile_repository.py
        validation_repository.py
      services/
        __init__.py
        fragment_service.py
        parse_service.py
        candidate_graph_service.py
        template_match_service.py
        ast_builder_service.py
        confidence_service.py
        rule_service.py
        dsl_renderer_service.py
        regeneration_service.py
        review_service.py
        trace_service.py
        link_service.py
      pipeline/
        __init__.py
        extraction_pipeline.py
      interfaces/
        __init__.py
        cli/
          __init__.py
          main.py
      resources/
        concepts/
          login_concepts.json
        results/
          default_results.json
        templates/
          default_templates.json
        profiles/
          base_profile.json
          domains/
            login_spec_profile.json
            api_security_profile.json
          documents/
            api_credential_security_test_profile.json
          generated/
            api_credential_security_test_profile.draft.json
        validations/
          login_validation_set.json
      tests/
        test_fragmentation.py
        test_template_matching.py
        test_ast_builder.py
        test_end_to_end_login.py
```

## モジュール責務

### `models/`

正準データ構造を定義する。

- `concept.py`: `Concept`
- `result_type.py`: `ResultType`
- `fragment.py`: `Fragment`, `RawFragment`, `AnalysisFragment`
- `candidate_graph.py`: `CandidateGraph`, `CandidateEdge`, `CandidateSlot`
- `ast.py`: ASTノード型
- `rule.py`: `Rule`
- `link.py`: `Link`
- `review.py`: `ReviewItem`
- `trace.py`: `ParseTrace`, `ConfidenceBreakdown`
- `profile.py`: `BaseProfile`, `DocumentProfile`, `FragmentRule`
- `template.py`: `TemplateDefinition`, `TemplatePattern`, `TemplateConstraint`
- `validation.py`: `ValidationSet`, `ValidationCase`

ルール:

- ここには解析ロジックを書かない
- `Pydantic` モデルのみ置く
- ASTノードの discriminated union をここで管理する

### `repositories/`

JSONやファイルからリソースを読む層。

- concept辞書のロード
- result辞書のロード
- template定義のロード
- profile定義のロード
- validation set のロード

ルール:

- 永続化の詳細を隠す
- 初期段階ではJSONファイル読み込みだけでよい
- 将来DB化しても `pipeline/` から見えるAPIは変えない
- `services/` は repository を直接知らず、必要な辞書や定義は `pipeline` から受け取る

### `services/`

純粋な業務ロジックを持つ層。

- `fragment_service.py`
  `base_profile` / effective profile を使って `raw_fragment` と `analysis_fragment` を生成
- `parse_service.py`
  形態素解析・係り受け解析のアダプタ
- `candidate_graph_service.py`
  解析結果から中間候補構造を作る
- `template_match_service.py`
  CandidateGraph と template の対応付け
- `ast_builder_service.py`
  template match から AST候補を作る
- `confidence_service.py`
  confidence と breakdown を計算
- `rule_service.py`
  AST候補から `Rule` を確定する
- `dsl_renderer_service.py`
  ASTからDSL文字列を生成
- `regeneration_service.py`
  ASTから確認用自然文を再生成
- `review_service.py`
  `Rule` と `generated_text` から `ReviewItem` を生成
- `trace_service.py`
  ParseTrace を構築する
- `link_service.py`
  Rule から Link を作る

ルール:

- `services/` 間の依存は最小化する
- I/O依存を直接持たない
- 可能な限りテストしやすい関数中心にする
- repository を直接読まず、必要なオブジェクトは引数で受け取る

### `pipeline/`

処理の順序を束ねる層。

MVPの主処理:

1. profileを読む
2. fragment化する
3. 解析する
4. CandidateGraph を作る
5. template match する
6. AST候補を作る
7. confidence評価する
8. Rule化する
9. DSLと generated_text を作る
10. ParseTrace と ReviewItem を返す

`pipeline/` は orchestration のみ担当し、個別ロジックは `services/` に置く。

加えて、`pipeline` は repository から辞書・template・profile・validation set をロードし、各 `service` へ明示的に渡す。

### `interfaces/`

CLIや将来のWeb UIの入口。

MVPでは CLI のみでよい。

候補:

- `python -m semantic_dsl_lab.interfaces.cli.main extract sample.txt`
- `python -m semantic_dsl_lab.interfaces.cli.main validate`

### `resources/`

初期データを置く。

- concept辞書
- result辞書
- template定義
- base_profile
- domain_profile
- document_profile
- generated document_profile draft
- validation set

MVPでは repo 管理下のJSONで十分。

Profile の CLI 運用例:

- `bootstrap-profile`
  対象文書から generated `document_profile.draft.json` と `profile_term_suggestions.json` を生成する
- `validate-profiles`
  deprecated field、extends、profile 配置の warning/error を確認する
- `promote-profile-terms`
  document/generated profile から selected term を domain profile へ昇格する。既定は dry-run
- `apply-approved --write`
  approved な profile rule と profile term settings を正本へ反映する

Profile 運用の基本フロー:

1. `bootstrap-profile` で generated draft を作る
2. 人が generated draft を削る
3. 本解析用に `documents/*.json` へ反映する
4. 再利用する語だけ `promote-profile-terms` で domain profile に昇格する
5. base profile は汎用構造ルールだけを保つ
6. domain/base を AI が直接更新しない

Profile 種別の扱い:

- `base`
  全文書共通。用語リストは原則置かない
- `domain`
  複数文書で再利用できるドメイン語・ルール
- `document`
  特定文書の approved profile。本解析で使う
- `generated`
  AI/機械生成 draft。人が削る前提で、本解析の正本ではない

## 依存方向

依存方向は以下を守る。

```text
interfaces -> pipeline -> repositories -> resources
                       -> services -> models
```

避けること:

- `models` が `services` を参照する
- `services` が `repositories` を直接参照する
- `repositories` が `pipeline` を参照する
- `interfaces` に業務ロジックを書く

## AST型の持ち方

Pythonでは `Pydantic v2` の discriminator でノードを表現する。

方針:

- すべてのノードに `op` を持たせる
- `op` を discriminator にする
- 必須フィールドは型で固定する
- `source_fragment_id` や `span` は基底クラスで共通化できる

例:

```python
from typing import Annotated, Literal, Union
from pydantic import BaseModel, Field


class AstNodeBase(BaseModel):
    op: str
    source_fragment_id: str | None = None


class EventNode(AstNodeBase):
    op: Literal["EVENT"]
    action: str
    result: str | None = None


class CountNode(AstNodeBase):
    op: Literal["COUNT"]
    target: "AstNode"
    value: int


AstNode = Annotated[
    Union[EventNode, CountNode],
    Field(discriminator="op"),
]
```

## Fragment設計

Fragmentは二層で持つ。

### raw_fragment

- 元文に忠実な最小分割単位
- char span を必ず持つ
- profileルール適用結果の監査用

### analysis_fragment

- AST生成に使う意味単位
- 複数 raw_fragment を束ねられる
- 前後文脈や previous_rule 候補を参照できる

この二層を分けることで、分割と解釈の責務を混ぜない。

## CandidateGraph設計

ASTの前に中間表現を置く。

理由:

- どこで失敗したか追いやすい
- template match の前段で候補を監査できる
- ASTに落ちない候補も保持できる

最低限含めたい情報:

- action candidate
- actor candidate
- object candidate
- result candidate
- condition candidate
- dependency/係り受け根拠
- matched concept ids
- unresolved candidates

モデルとしては `models/candidate_graph.py` を置き、少なくとも以下を含める。

- `CandidateGraph`
- `CandidateNode`
- `CandidateEdge`
- `CandidateSlot`
- `CandidateEvidence`

## MVPで実装する範囲

最初はログイン系サンプル4文に絞る。

対象:

- `T001`
- `T002`
- `T003`
- `T004`
- `T005`

やらないこと:

- 任意自然文の高汎用対応
- 自動profile最適化
- DB保存
- Web UI

## 実装順

### Step 1

プロジェクト骨格を作る。

- `pyproject.toml`
- `src/semantic_dsl_lab/`
- `tests/`
- `resources/`

### Step 2

Pydanticモデルを先に固める。

優先:

- `Fragment`
- `AST`
- `Rule`
- `ReviewItem`
- `ParseTrace`
- `CandidateGraph`
- `TemplateDefinition`

### Step 3

resources を作る。

- login concepts
- default results
- T001-T005 templates
- base_profile
- login domain_profile
- generated document_profile draft

### Step 4

サービスを下から作る。

順序:

1. `fragment_service`
2. `candidate_graph_service`
3. `template_match_service`
4. `ast_builder_service`
5. `confidence_service`
6. `dsl_renderer_service`
7. `regeneration_service`
8. `review_service`
9. `trace_service`

### Step 5

`extraction_pipeline` で一気通しする。

入力:

- source_text
- profile ids

出力:

- fragments
- rules
- review items
- parse traces

### Step 6

E2Eテストを書く。

最低限:

- architecture.md の4文サンプルが期待 DSL まで到達する
- `ReviewItem` が生成される
- `ParseTrace` に template id が入る

## 将来の Rust 移行を見据えた切り方

後で Rust に移しやすいのは以下。

- AST models
- fragment/profile evaluation
- confidence calculation
- link generation
- validation execution

逆に Python に残しやすいのは以下。

- NLPライブラリ接続
- 実験的テンプレート調整
- review補助スクリプト
- LLM補助呼び出し

そのため、最初から `services/` を pure logic 寄りに分けておく価値がある。

## 推奨技術

- Python 3.12+
- Pydantic v2
- pytest
- ruff
- mypy

NLP候補:

- SudachiPy
- spaCy / GiNZA

## 初手の結論

はい、Pythonで作るのが良い。

ただし「とりあえず1ファイルで作る」ではなく、最初にこの設計書ベースでモジュール分割を決めてから入るのが良い。MVP速度を落とさず、後から Rust 化したくなった時にも崩れにくい。
