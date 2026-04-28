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
3. `./scripts/update_locks.sh`
4. `git diff requirements.lock requirements-dev.lock` で更新範囲を確認する
5. `python scripts/check_dependency_policy.py` を実行する
6. `python3 -m pytest -q`
7. `python3 -m ruff check .`
8. `python3 -m mypy src tests`

## lock 更新コマンド

```bash
./scripts/update_locks.sh
```

このスクリプトは一時 virtualenv を使って:

- `requirements.in` から `requirements.lock`
- `requirements-dev.in` から `requirements-dev.lock`

を再生成する。`requirements-dev.lock` は runtime 側を `-r requirements.lock` で参照し、dev / build の差分だけを持つ。

## GitHub Actions の pin 方針

- workflow の action / reusable workflow は commit SHA で pin する
- 行末コメントに対応する semver tag を残す
- Dependabot で GitHub Actions 更新を継続し、SHA pin の更新 PR を受ける

## NLP 依存の扱い

`SudachiPy` / `GiNZA` / `spaCy` は依存木が大きく、CI 時間や脆弱性面の影響も大きい。

ルール:

- default runtime には追加しない
- 追加する場合は `[project.optional-dependencies].nlp` に限定する
- lock file への影響を review で確認してから入れる
- 辞書や model download が必要な依存は CI とローカル手順を明示してから入れる

現状の optional NLP backend は次の通り。

- `SudachiPy`
- `sudachidict_core`

`ParseService` は default では heuristic backend を使い、`SudachiPy` が利用可能な環境では optional backend として切り替えられる。
heuristic backend が標準系であり、stopword / chunk boundary / 述語正規化 / code token handling を含む base heuristic を Sudachi なしで育てることを優先する。
`SudachiPy` は bootstrap / extract の精度向上オプションであって必須依存ではない。heuristic backend の限界を Sudachi 必須化で埋めるのではなく、まず optional なしでも動く本流品質を上げる。
Sudachi の有無で `ParseResult` の shape は変えない。backend ごとの差分は主に tokenization に閉じ、`chunks` / `shallow_roles` は共通後処理で補完する。
