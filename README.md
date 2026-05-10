# semantic-dsl-lab

低 LLM 依存で自然文を `DocumentBlock` / `Fragment` / `CandidateGraph` / `AST` / `Rule` / `Link` に落とし込み、人間確認を通じて辞書・テンプレート・分割プロファイルを育てる実験リポジトリ。

## 目的

自然文の仕様文や会話文を、機械処理しやすい中間表現へ変換する。

狙いは「LLM に全文理解させる」ことではなく、形態素解析・係り受け解析・辞書・テンプレートで可能な限り機械的に構造化し、LLM は補助に限定すること。

## 全体フロー

```text
入力文書
→ DocumentBlock 化
→ Fragment 分割
→ CandidateGraph 生成
→ Template Match
→ AST / Rule 生成
→ Link 生成
→ review / fallback 判定
→ 人間確認
→ 辞書・テンプレート・profile へ反映
```

## 主要概念

- `DocumentBlock`: 文書を見出し・段落・表・箇条書きなどに正規化した構造単位
- `Fragment`: AST 生成の前段で使う断片。`raw_fragment` と `analysis_fragment` を分けて扱う
- `CandidateGraph`: 辞書一致、結果語、文脈特徴を束ねた中間表現
- `AST`: DSL の正準表現。自然文から直接 JSON 化せず、AST を中心に据える
- `Rule`: AST を中核に持つ保存単位。元文、DSL、confidence、review 用情報をまとめる
- `Link`: `Rule` と `concept` / `result` / `DocumentBlock` / `Rule` の関係を表す外部 link

## 最小実行コマンド

```bash
python -m semantic_dsl_lab.interfaces.cli.main extract "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
```

## 開発チェック

```bash
python3 -m pytest -q
python3 -m ruff check .
python3 -m mypy src tests
python scripts/check_dependency_policy.py
```

## 詳細設計

次の 3 文書は現行実装の説明というより、resource/session 境界を整理するための導入予定契約である。

- [architecture](docs/architecture.md)
- [requirements](docs/requirements.md)
- [requirements specification](docs/requirements-specification.md)
- [resolved resource bundle](docs/resolved-resource-bundle.md)
- [profile stack](docs/profile-stack.md)
- [promotion target](docs/promotion-target.md)
- [document block and fragment](docs/document-block-and-fragment.md)
- [traceability and links](docs/traceability-and-links.md)
- [llm fallback policy](docs/llm-fallback-policy.md)
- [validation strategy](docs/validation-strategy.md)
- [dependency management](docs/dependency-management.md)
- [roadmap](docs/roadmap.md)
- [python architecture](docs/python-architecture.md)
