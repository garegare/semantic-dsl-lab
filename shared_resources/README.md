# Resources Layout

`shared_resources/` は「作業中の一時成果物置き場」ではなく、repo 共有の shared baseline を置く場所とする。

ここに置いてよいもの:

- fallback として参照される最小 default resource
- 複数 session / 複数文書で再利用する approved shared resource
- shared normalization
- shared concept registry

ここに置かないもの:

- 特定 session 専用の override
- bootstrap 中の draft candidate
- compile 済み temporary resource
- session 専用の registry runtime view
- sample 文書専用 fixture

基本方針は次の通り。

- `shared_resources/` は shared baseline
- `sessions/<session-id>/` は実行時の resolved resource context
- `tests/fixtures/resources/` は sample / regression fixture

## Current Directories

- `bootstrap/seeds/`
  任意の bootstrap 補助 seed。基本入力は元文書であり、必須前提にはしない。
- `concept_registries/`
  承認済み shared concept registry。
- `concepts/`
  approved shared concept resource。
- `normalization/`
  shared normalization cluster / bridge。
- `profiles/`
  shared profile resource。
- `results/`
  approved shared result resource。
- `templates/`
  approved shared template resource。

## Reserved Directories

次のディレクトリは将来の shared resource 配置のために確保している。

- `profiles/documents/`
  人確認済み document profile を置く。
- `profiles/generated/`
  generated draft profile の shared 保管先を明示したい場合に使う。
  ただし通常の作業中 draft は session / artifact 側を優先する。
- `registry_patches/`
  shared 昇格前の registry patch artifact を置く場合の置き場。
- `validations/`
  shared validation set の置き場。
