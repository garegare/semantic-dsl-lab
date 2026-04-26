# Dependency Management

## 方針

- runtime 依存は `pyproject.toml` の `[project.dependencies]` と `requirements.lock` で管理する
- dev / build 依存は `requirements-dev.lock` で分けて管理する
- CI は lock file から install し、`pip install --no-build-isolation --no-deps -e .` でローカル package だけを載せる
- 脆弱性監査は `pip-audit` と `osv-scanner` の両方で行う
- 更新は Dependabot で継続的に検知する

## ファイル

- `requirements.in`
  runtime の解決元
- `requirements-dev.in`
  dev / build の解決元
- `requirements.lock`
  runtime の固定版
- `requirements-dev.lock`
  dev / build の固定版

## 更新手順

1. `requirements.in` または `requirements-dev.in` と `pyproject.toml` を更新する
2. lock file を更新する
3. `python scripts/check_dependency_policy.py` を実行する
4. `python3 -m pytest -q`
5. `python3 -m ruff check .`
6. `python3 -m mypy src tests`

## NLP 依存の扱い

`SudachiPy` / `GiNZA` / `spaCy` は依存木が大きく、CI 時間や脆弱性面の影響も大きい。

ルール:

- default runtime には追加しない
- 追加する場合は `[project.optional-dependencies].nlp` に限定する
- lock file への影響を review で確認してから入れる
- 辞書や model download が必要な依存は CI とローカル手順を明示してから入れる
