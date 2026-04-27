# Traceability and Links

## AST 内 provenance

AST ノードは `AstNodeProvenance` を持つ。

- `source_fragment_id`
- `source_block_id`
- `span`
- `evidence_refs`

この provenance は「その AST ノードが元文のどこから来たか」を追うための内部情報で、外部公開用 link とは役割を分ける。

## External Link

`Link` は `Rule` と他の実体の関係を表す保存データ。

現行モデルでは `from_type / from_id / to_type / to_id / role / evidence` を持ち、`confirmed` / `candidate` / `needs_review` を区別する。

主な link は次の通り。

- `Rule -> concept`
- `Rule -> result`
- `Rule -> DocumentBlock`
- `Rule -> Fragment`
- `Rule -> Rule`

## rule -> fragment / concept / document block

`LinkService` は、まず AST と fragment 文脈から確定できる link を作る。

- `derived_from`
- `source_fragment`
- `source_block`
- `actor`
- `action`
- `object`
- `condition.*`
- `target`

AST ノードの provenance と、外部 link の役割を混同しないことが重要。

## rule -> rule

`Rule -> Rule` は、例外関係、依存関係、上書き関係、参照関係を表す。

現行実装ではこの関係は主に設計上の拡張点として扱う。`EXCEPT` のような構造や、文書横断の関係をまとめる段階を stage2 と考えると分かりやすい。

## Link 生成 stage1 / stage2

- stage1: AST と fragment から局所的に作れる link を生成する
- stage2: 複数 `Rule` をまたぐ関係や文書レベルの集約 link を作る

stage1 は現在の `LinkService.build()` に相当し、stage2 は今後の集約・正規化レイヤーとして扱う。

