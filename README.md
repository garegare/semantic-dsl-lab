# semantic-dsl-lab

低LLM依存で自然文を概念IDとASTへ変換し、人間確認を通じて辞書・テンプレート・分割プロファイルを育てていくルール抽出エンジンの実験リポジトリ。

## 目的

自然文の仕様文・会話文を、機械処理しやすい中間表現へ変換する。

狙いは「LLMに全文理解させる」ことではなく、以下を実現すること。

- 形態素解析・係り受け解析・辞書・テンプレートで可能な限り機械的にAST化する
- LLMは未知語・曖昧表現・低confidenceの場合だけ補助的に使う
- 人間が元文と再生成文を比較して承認・修正できる
- 承認結果を概念辞書・テンプレート・分割ルールに反映し、徐々に機械処理率を上げる

## MVP入出力

MVP入力:

- `source_text`
- `base_profile`
- `document_profile`
- concept dictionary
- result dictionary
- template definitions

MVP出力:

- `Fragment`
- `Rule(AST)`
- `DSL`
- `generated_text`
- `ReviewItem`
- `ParseTrace`

## 基本方針

### 1. 自然文を直接JSON化しない

自然文はまず、概念IDとASTに変換する。DSLはASTから生成すればよく、内部の正準表現はASTとする。

元文:

```text
ログイン失敗が5回連続した場合、システムはアカウントをロックする。
```

AST:

```json
{
  "op": "WHEN",
  "condition": {
    "op": "COUNT",
    "target": {
      "op": "CONSECUTIVE",
      "target": {
        "op": "EVENT",
        "action": "C_LOGIN",
        "result": "RESULT_FAILURE"
      }
    },
    "value": 5
  },
  "rule": {
    "op": "SHALL",
    "actor": "C_SYSTEM",
    "action": "C_LOCK",
    "object": "C_ACCOUNT"
  }
}
```

派生DSL:

```text
WHEN(
  COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5),
  SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT)
)
```

### 2. 長文は1つのASTに押し込まない

長い仕様文は、複数の小さいrule ASTに分解する。

元文:

```text
ログイン失敗が5回連続した場合、アカウントをロックする。
ただし管理者アカウントは対象外とする。
ロックされたアカウントは、管理者が解除できる。
```

AST / DSLイメージ:

```text
R-001:
WHEN(
  COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5),
  SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT)
)

R-002:
EXCEPT(R-001, TARGET(C_ADMIN_ACCOUNT))

R-003:
WHEN(
  STATE(C_ACCOUNT, LOCKED),
  MAY(C_ADMIN, C_UNLOCK, C_ACCOUNT)
)
```

### 3. 単語は概念ID化する

自然文の語彙をそのまま使わず、内部では `concept_id` で扱う。

```text
ログイン                 -> C_LOGIN
失敗                     -> RESULT_FAILURE
成功                     -> RESULT_SUCCESS
システム                 -> C_SYSTEM
アカウント               -> C_ACCOUNT
管理者                   -> C_ADMIN
管理者アカウント         -> C_ADMIN_ACCOUNT
ロックする               -> C_LOCK
ロック解除する           -> C_UNLOCK
```

「ログイン失敗」は固定語として扱わず、原則として以下に分解する。

```text
EVENT(C_LOGIN, RESULT_FAILURE)
```

### 4. フラグメント分割ルールを二層化する

文書の分割は一枚岩のロジックにしない。フラグメント分割ルールは共通化部分と文書特化部分に分ける。

- `base_profile`: 全文書共通の標準ルール
- `document_profile`: 文書ごとの追加・上書き・無効化ルール

`base_profile` では、句点、接続詞、条件節、ただし書き、列挙など一般的な分割規則を扱う。
`document_profile` では、業務文書や規約文書ごとの定型句、例外句、見出し構造、箇条書き記法などを追加調整する。

MVPでは `base_profile + 手書きdocument_profile` を前提とする。AIによる `document_profile` 改善候補の提案は後続フェーズで扱う。

## 全体フロー

```text
入力テキスト
→ フラグメント分割                     [機械]
  - base_profile 適用
  - document_profile 適用
→ 形態素解析                           [機械]
→ 係り受け解析                         [機械]
→ 用語候補抽出                         [機械]
→ 概念辞書照合                         [機械]
→ CandidateGraph生成                   [機械]
→ TemplateMatch                        [機械]
→ AST候補生成                          [機械]
→ confidence算出                       [機械]
→ Rule化                               [機械]
→ rule / concept / link として保存      [機械]
→ ASTからDSLを生成                      [任意]
→ ASTから確認用自然文を再生成           [機械]
→ 元文と再生成文を人間が確認            [人]
→ 低confidenceのみLLM補助               [任意]
→ 承認・修正結果を辞書/テンプレート/プロファイルへ反映 [機械 + 人]
```

## 主要コンポーネント

- Fragmenter: `base_profile` / `document_profile` に基づくフラグメント分割
- Parser: 形態素解析、係り受け解析
- Terminology Extractor: 用語候補抽出、概念候補の切り出し
- Concept Resolver: 概念辞書・結果語辞書との照合
- CandidateGraph Builder: 構文候補と概念候補の中間表現を構築
- Template Matcher: 既知テンプレートとの照合
- AST Builder: AST候補生成と `unresolved` 抽出
- Rule Assembler: confidence評価後にAST候補を `Rule` として確定
- DSL Renderer: ASTからDSLを生成
- Confidence Evaluator: confidence算出とレビュー要否判定
- Text Regenerator: ASTから確認用自然文を再生成
- Review Pipeline: 承認・修正・却下の管理
- Learning Loop: concept辞書・template候補・profile候補への反映
- Link Builder: rule-concept / rule-rule 関係の構築
- Document Composer: concept起点の再構成文書生成

## 依存関係運用

- CI は `requirements-dev.lock` から install する
- runtime lock は `requirements.lock`、dev / build lock は `requirements-dev.lock` に分ける
- 脆弱性監査は `pip-audit` と `osv-scanner` で行う
- Dependabot で Python 依存と GitHub Actions を継続更新する
- `SudachiPy` / `GiNZA` / `spaCy` のような重い NLP 依存は default runtime に入れず、必要なら `nlp` optional dependency として review 前提で扱う

詳細は [docs/dependency-management.md](docs/dependency-management.md) を参照。

## プロファイル設計

### base_profile

全文書共通の標準ルールを持つ。

- 文境界の基本規則
- 条件節、例外節、許可節、義務節の一般パターン
- 接続詞やただし書きの分割規則
- 一般的な箇条書き、番号付き項目、見出し下の文の扱い

### document_profile

文書ごとの追加・上書き・無効化ルールを持つ。

- ドメイン固有の定型句
- 文書固有の例外表現
- セクション記法や箇条書き記法の差異
- `base_profile` では過分割・未分割になるケースの補正

### 運用方針

- まず `base_profile` を適用する
- 必要に応じて `document_profile` で追加・上書き・無効化する
- MVPでは手書きの `document_profile` を使う
- レビューで頻出する分割ミスは後続フェーズで `document_profile` 候補として蓄積する
- 蓄積された候補はバリデーションを通したうえで、必要に応じてAIに最適化案を出させる
- AI提案は自動適用せず、人間承認を通して反映する

## データモデル

### Concept

概念辞書。

```json
{
  "concept_id": "C_LOGIN",
  "type": "action",
  "canonical_name": "ログイン",
  "aliases": ["ログインする", "サインイン", "login"],
  "description": "",
  "parent_concept_id": null,
  "status": "approved",
  "source_refs": []
}
```

`type` 候補:

- `entity`
- `role`
- `action`
- `event`
- `state`
- `attribute`
- `result`
- `value`
- `modifier`

### ResultType

成功・失敗・完了などの汎用結果語。

```json
{
  "result_id": "RESULT_FAILURE",
  "canonical_name": "失敗",
  "aliases": ["失敗する", "エラー", "異常終了", "不成功"],
  "status": "approved"
}
```

初期候補:

```json
[
  {
    "result_id": "RESULT_SUCCESS",
    "canonical_name": "成功",
    "aliases": ["成功する", "正常終了", "完了"]
  },
  {
    "result_id": "RESULT_FAILURE",
    "canonical_name": "失敗",
    "aliases": ["失敗する", "エラー", "異常終了", "不成功"]
  },
  {
    "result_id": "RESULT_CANCELLED",
    "canonical_name": "取消",
    "aliases": ["取消", "キャンセル", "中止"]
  },
  {
    "result_id": "RESULT_EXPIRED",
    "canonical_name": "期限切れ",
    "aliases": ["期限切れ", "タイムアウト"]
  },
  {
    "result_id": "RESULT_REJECTED",
    "canonical_name": "却下",
    "aliases": ["却下", "拒否", "否認"]
  }
]
```

### Rule

ASTを中核に持つruleの保存単位。

```json
{
  "rule_id": "R-001",
  "source_ref": "S1",
  "source_text": "ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
  "ast": {
    "op": "WHEN",
    "condition": {
      "op": "COUNT",
      "target": {
        "op": "CONSECUTIVE",
        "target": {
          "op": "EVENT",
          "action": "C_LOGIN",
          "result": "RESULT_FAILURE"
        }
      },
      "value": 5
    },
    "rule": {
      "op": "SHALL",
      "actor": "C_SYSTEM",
      "action": "C_LOCK",
      "object": "C_ACCOUNT"
    }
  },
  "dsl": "WHEN(COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5), SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT))",
  "confidence": 0.92,
  "status": "draft",
  "unresolved": [],
  "generated_text": "ログインが5回連続で失敗した場合、システムはアカウントをロックしなければならない。"
}
```

`status` 候補:

- `draft`
- `needs_review`
- `approved`
- `rejected`

補足:

- `Rule` は可能な限り `fragment_id` を参照し、どの断片から生成されたか追跡できるようにする
- ASTノードには必要に応じて `span` や `source_fragment_id` を持たせ、元文のどこから得られた要素か辿れるようにする

### Fragment

フラグメント分割結果そのものを保持する。分割後の断片を first-class data として扱い、AST・レビュー・profile改善の共通参照点にする。

`Fragment` は少なくとも以下の二層を区別する。

- `raw_fragment`: 元文上の最小分割単位
- `analysis_fragment`: AST生成に使う文脈付き断片

`raw_fragment` は文字列上の分割結果を忠実に保持し、`analysis_fragment` は前後関係や結合結果を含めて意味解釈に使う。

```json
{
  "fragment_id": "F-001",
  "fragment_kind": "raw_fragment",
  "source_ref": "S1",
  "text": "ログイン失敗が5回連続した場合、",
  "span": {
    "start": 0,
    "end": 18
  },
  "document_profile_id": "login-spec-profile",
  "base_profile_version": "2026-04-26",
  "applied_rules": ["BP-010", "FP-001"],
  "parent_fragment_id": null,
  "sequence": 1,
  "status": "active"
}
```

用途:

- ASTノードと元文の対応付け
- 分割ミスのレビューと再現
- `document_profile` 改善候補の抽出
- 差分比較時の局所再解析

`analysis_fragment` 例:

```json
{
  "fragment_id": "F-010",
  "fragment_kind": "analysis_fragment",
  "source_ref": "S1",
  "text": "ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
  "raw_fragment_ids": ["F-001", "F-002"],
  "context_window": {
    "prev_fragment_id": null,
    "next_fragment_id": "F-003"
  },
  "status": "active"
}
```

### Link

`rule` と `concept`、`rule` と `rule` の関係。

```json
{
  "link_id": "L-001",
  "from_type": "rule",
  "from_id": "R-001",
  "to_type": "concept",
  "to_id": "C_LOGIN",
  "role": "condition.event.action"
}
```

`role` 例:

- `condition`
- `condition.event`
- `condition.event.action`
- `condition.event.result`
- `actor`
- `action`
- `object`
- `target`
- `exception`
- `applies_to`
- `depends_on`
- `modifies`

### ReviewItem

人間確認用。

```json
{
  "review_id": "REV-001",
  "rule_id": "R-001",
  "source_text": "ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
  "generated_text": "ログインが5回連続で失敗した場合、システムはアカウントをロックしなければならない。",
  "confidence": 0.92,
  "unresolved": [],
  "review_status": "pending",
  "reviewer_note": ""
}
```

`review_status` 候補:

- `pending`
- `approved`
- `edited`
- `rejected`

### ParseTrace

どの辞書、テンプレート、profileルール、推論手順を使ってASTが生成されたかを記録する。説明可能性とデバッグ性のための内部監査データ。

```json
{
  "trace_id": "PT-001",
  "rule_id": "R-001",
  "fragment_ids": ["F-001", "F-002"],
  "template_id": "T001",
  "concept_matches": [
    {
      "surface": "ログイン",
      "concept_id": "C_LOGIN",
      "score": 0.98
    },
    {
      "surface": "失敗",
      "result_id": "RESULT_FAILURE",
      "score": 0.97
    }
  ],
  "profile_rules": ["BP-010", "FP-001"],
  "decision_log": [
    "condition clause detected",
    "matched consecutive-count obligation template"
  ],
  "confidence_breakdown": {
    "split_confidence": 0.95,
    "parse_confidence": 0.88,
    "concept_confidence": 0.97,
    "template_confidence": 0.94
  }
}
```

用途:

- なぜそのASTになったかの説明
- 誤解析時の原因切り分け
- LLM補助の投入地点の特定
- profileやtemplate変更の影響分析

### FragmentProfile

分割ルールの保存単位。

```json
{
  "profile_id": "login-spec-profile",
  "profile_type": "document",
  "extends": "base_profile",
  "rules": [
    {
      "rule_id": "FP-001",
      "action": "add",
      "pattern": "ただし.+対象外",
      "effect": "split_as_exception"
    },
    {
      "rule_id": "FP-002",
      "action": "override",
      "pattern": "XされたYは",
      "effect": "split_as_state_condition"
    }
  ],
  "status": "draft"
}
```

### ValidationSet

templateやprofileの変更時に、既知ケースが壊れていないか確認するための固定サンプル群。

```json
{
  "validation_set_id": "VS-LOGIN-001",
  "name": "login rules regression set",
  "document_class": "auth_spec",
  "cases": [
    {
      "case_id": "VC-001",
      "source_text": "ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
      "expected_fragments": [
        "ログイン失敗が5回連続した場合、",
        "システムはアカウントをロックする。"
      ],
      "expected_template_id": "T001",
      "expected_dsl": "WHEN(COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5), SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT))"
    }
  ],
  "status": "active"
}
```

用途:

- `base_profile` / `document_profile` 更新時の回帰確認
- template追加や変更時の安全確認
- AIによるprofile最適化案の採否判定
- confidence閾値や抽出戦略変更時の比較評価

## ASTノード

初期ASTノードは以下。DSLはこれらのASTノードからレンダリングする。

条件系:

```text
WHEN(condition, rule)
IF(condition, rule)
AFTER(event, rule)
BEFORE(event, rule)
WHILE(condition, rule)
```

イベント系:

```text
EVENT(action, result?)
STATE(entity, state)
CHANGE(entity, attribute, from?, to?)
```

回数・順序系:

```text
COUNT(target, number)
CONSECUTIVE(target)
AT_LEAST(number, target)
AT_MOST(number, target)
```

義務・許可・禁止系:

```text
SHALL(actor, action, object)
MAY(actor, action, object)
MUST_NOT(actor, action, object)
SHOULD(actor, action, object)
```

例外・対象系:

```text
EXCEPT(rule, condition_or_target)
TARGET(concept)
APPLIES_TO(rule, target)
```

更新系:

```text
UPDATE(actor, attribute, target)
SET(actor, attribute, target, value)
CLEAR(actor, attribute, target)
```

### ノード型定義

実装時は `op` ごとに必須フィールドを固定する。最低限の初期型は以下を想定する。

`EVENT`

```json
{
  "op": "EVENT",
  "action": "concept_id",
  "result": "result_id | null"
}
```

`STATE`

```json
{
  "op": "STATE",
  "entity": "concept_id",
  "state": "concept_id"
}
```

`COUNT`

```json
{
  "op": "COUNT",
  "target": "ast_node",
  "value": 5
}
```

`CONSECUTIVE`

```json
{
  "op": "CONSECUTIVE",
  "target": "ast_node"
}
```

`WHEN`

```json
{
  "op": "WHEN",
  "condition": "ast_node",
  "rule": "ast_node"
}
```

`SHALL`

```json
{
  "op": "SHALL",
  "actor": "concept_id",
  "action": "concept_id",
  "object": "concept_id"
}
```

`MAY`

```json
{
  "op": "MAY",
  "actor": "concept_id",
  "action": "concept_id",
  "object": "concept_id"
}
```

`EXCEPT`

```json
{
  "op": "EXCEPT",
  "rule_ref": "rule_id",
  "target": "ast_node"
}
```

`UPDATE`

```json
{
  "op": "UPDATE",
  "actor": "concept_id",
  "attribute": "concept_id",
  "target": "concept_id | null"
}
```

## 既知テンプレート

### T001: 条件 + 義務

対象文例:

- `XがN回連続した場合、AはBをCする`
- `XがN回連続した場合、AはBをCしなければならない`

変換:

```text
WHEN(
  COUNT(CONSECUTIVE(X), N),
  SHALL(A, C, B)
)
```

### T002: できる

対象文例:

- `AはBをCできる`
- `BはAがCできる`

変換:

```text
MAY(A, C, B)
```

### T003: 対象外

対象文例:

- `ただしXは対象外`
- `Xを除く`
- `Xの場合は除外する`

変換:

```text
EXCEPT(previous_rule, TARGET(X))
```

注意:

- `previous_rule` を機械的に一意に決められない場合は `needs_review` にする

### T004: 成功時更新

対象文例:

- `Xに成功した場合、AはBを更新する`
- `Xが成功した場合、AはBを更新する`

変換:

```text
WHEN(
  EVENT(X, RESULT_SUCCESS),
  UPDATE(A, B, target?)
)
```

注意:

- `target` が不明なら `unresolved` に追加する

### T005: 状態条件

対象文例:

- `XされたYは、AがBできる`
- `X状態のYは、AがBできる`

変換:

```text
WHEN(
  STATE(Y, X),
  MAY(A, B, Y)
)
```

## confidence算出

初期ルール:

- `+0.30` フラグメント分割に成功
- `+0.20` 係り受け解析で主述/目的語が取れた
- `+0.20` 全主要語が概念辞書に一致
- `+0.20` 既知テンプレートに一致
- `+0.10` `unresolved` が空

判定:

- `0.85` 以上: 自動 `draft` 生成。reviewは軽確認
- `0.60〜0.85`: `needs_review`
- `0.60` 未満: LLM補助または人間確認

補足:

- 単一の `confidence` だけでなく、`split_confidence` / `parse_confidence` / `concept_confidence` / `template_confidence` の内訳も保持する
- LLM補助は総合値だけでなく、どの内訳が低いかを見て投入箇所を決める

## LLMを使う条件

LLMは常時使わない。以下の場合のみ使用候補にする。

- 未知語がある
- 既存概念と同義か別概念か判定できない
- テンプレートに一致しない
- 係り受け候補が複数ある
- 例外の適用先が不明
- confidenceが `0.60` 未満
- 人間が `LLM補助` を明示的に実行した

LLMにやらせること:

- 未知語の `concept_id` 候補提案
- 既存概念との類似候補提案
- 自然文に対応しそうなAST候補提案
- `unresolved` の抽出
- 新しいテンプレート候補の提案
- `document_profile` の追加・上書き・無効化候補の提案
- `ValidationSet` に対する改善案の自己評価補助

LLMにやらせないこと:

- 承認済みデータの自動上書き
- 正本ルールの確定
- 人間承認なしの概念マージ
- 人間承認なしのテンプレート追加
- 人間承認なしのprofile変更

## 確認方法

確認はJSONではなく、元文と再生成文の比較で行う。必要に応じてASTと派生DSLを補助表示する。

表示項目:

```text
元文:
ログイン失敗が5回連続した場合、システムはアカウントをロックする。

再生成文:
ログインが5回連続で失敗した場合、システムはアカウントをロックしなければならない。

AST:
{
  "op": "WHEN",
  "condition": {
    "op": "COUNT",
    "target": {
      "op": "CONSECUTIVE",
      "target": {
        "op": "EVENT",
        "action": "C_LOGIN",
        "result": "RESULT_FAILURE"
      }
    },
    "value": 5
  },
  "rule": {
    "op": "SHALL",
    "actor": "C_SYSTEM",
    "action": "C_LOCK",
    "object": "C_ACCOUNT"
  }
}

DSL:
WHEN(
  COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5),
  SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT)
)
```

確認観点:

- 条件は同じか
- 回数は同じか
- 連続性は同じか
- 主体は同じか
- 動作は同じか
- 対象は同じか
- 義務/許可/禁止の強さは同じか
- 例外が落ちていないか
- フラグメント分割が適切か

承認時:

- `Rule.status = approved`
- `ReviewItem.review_status = approved`
- 使用された `concept` / `link` / `template` の利用回数を更新

修正時:

- 修正後ASTを保存
- 必要ならASTから再度DSLを生成する
- 修正差分を記録
- 必要なら `concept` 辞書・`template` 候補・`document_profile` 候補へ反映
- 分割ミスや誤対応があれば `Fragment` と `ParseTrace` を参照して改善点を特定する

## 周辺文書生成

`rule` / `concept` / `link` を使って、確認用の再構成文書を生成できること。

例: `C_ACCOUNT` を起点にした場合

収集対象:

- `C_ACCOUNT` にlinkされたrule
- `C_ACCOUNT` を `object` / `target` / `condition` に持つrule
- それらのruleに `EXCEPT` / `applies_to` / `depends_on` で接続されたrule

出力例:

```text
アカウントに関する仕様
1. ログインが5回連続で失敗した場合、システムはアカウントをロックしなければならない。
2. ただし、管理者アカウントはこのロックの対象外とする。
3. ロックされたアカウントは、管理者がロック解除できる。
```

注意:

- 再構成文書は正本ではない
- 正本は `source_text + AST + concept/link` である

## 初期ログイン系サンプル

入力:

```text
S1: ログイン失敗が5回連続した場合、システムはアカウントをロックする。
S2: ただし管理者アカウントはロック対象外とする。
S3: ロックされたアカウントは、管理者がロック解除できる。
S4: ログインに成功した場合、システムは最終ログイン日時を更新する。
```

期待AST対応DSL:

```text
R-001:
WHEN(
  COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5),
  SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT)
)

R-002:
EXCEPT(R-001, TARGET(C_ADMIN_ACCOUNT))

R-003:
WHEN(
  STATE(C_ACCOUNT, LOCKED),
  MAY(C_ADMIN, C_UNLOCK, C_ACCOUNT)
)

R-004:
WHEN(
  EVENT(C_LOGIN, RESULT_SUCCESS),
  UPDATE(C_SYSTEM, C_LAST_LOGIN_AT, C_ACCOUNT)
)
```

期待再生成文:

```text
1. ログインが5回連続で失敗した場合、システムはアカウントをロックしなければならない。
2. ただし、管理者アカウントはこのロックの対象外とする。
3. ロックされたアカウントは、管理者がロック解除できる。
4. ログインに成功した場合、システムはアカウントの最終ログイン日時を更新しなければならない。
```

## 実装優先順

### Phase 1: ログイン系だけで動く最小版

- `source_text` 入力
- `base_profile` によるフラグメント分割
- 必要最小限の `document_profile` 適用
- `Fragment` 保存
- 概念辞書JSON
- 結果語辞書JSON
- 既知テンプレート数個
- `CandidateGraph` 生成
- `TemplateMatch`
- AST候補生成
- confidence評価
- Rule化
- ASTからDSL生成
- 再生成文生成
- `ReviewItem` 生成
- `ParseTrace` の最小記録

### Phase 2: 確認・修正

- 元文 / 再生成文 / AST / DSLの確認画面
- `approved` / `rejected` / `edited` 管理
- 修正後AST保存
- `concept` 辞書への追加候補生成
- `document_profile` への追加候補生成
- `Fragment` / `ParseTrace` を用いた修正理由の記録

### Phase 2.5: profile改善の準備

- レビュー結果から `document_profile` 改善候補を収集
- `ValidationSet` を用いて改善候補の妥当性を確認
- AIによるprofile提案を試すための評価導線を用意

### Phase 3: linkと周辺文書生成

- `rule -> concept` link生成
- `rule -> rule` link生成
- concept起点の関連rule収集
- 再構成文書生成
- `ValidationSet` の初期整備

### Phase 4: LLM補助

- 低confidenceのみLLM実行
- 未知語候補
- AST候補
- `unresolved` 候補
- template候補
- profile候補
- `ValidationSet` を用いた提案の検証補助

## 非目標

初期段階では以下をやらない。

- 任意の自然文を完全自動理解する
- LLMに全件解析させる
- 複雑な長文を1つのASTに押し込む
- 人間確認なしで概念マージする
- 再生成文書を正本にする

## READMEの使い方

このREADMEは、以下の用途を兼ねる設計メモとして扱う。

- 実装依頼にそのまま貼るための要求仕様
- MVPのスコープ固定
- 辞書、テンプレート、profile、レビュー導線の責務分離の確認
- `Fragment` / `ParseTrace` / `ValidationSet` を含む運用設計の確認
- LLM利用境界の明文化

## 最初のタスク

Initial tasks:

1. Pythonプロジェクト作成
2. Pydanticモデル定義
3. サンプル辞書作成
4. `T001` / `T002` / `T003` テンプレート実装
5. サンプル4文をAST化するテスト作成
6. AST→DSL→再生成文を出力
