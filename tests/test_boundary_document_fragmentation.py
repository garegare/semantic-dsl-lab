from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.repositories.result_repository import ResultRepository
from semantic_dsl_lab.services.candidate_graph_service import CandidateGraphService
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.parse_service import ParseService
from tests.resource_paths import TEST_RESOURCES_DIR
from tests.sample_pipeline import SampleExtractionPipeline


def build_boundary_source_text() -> str:
    return """# 認証仕様テスト文書
## 0. note の適用範囲
> 注意: 上記の監査ログは90日保持する。
> ただし障害対応時は対象外とする。
## 1. ログイン制御
ログイン失敗が5回連続した場合、システムはアカウントをロックする。
ただし管理者アカウントは対象外とする。
上記の場合、システムは監査ログを記録する。
同様とする。
## 2. 箇条書きの文脈継承
管理者は以下を実行できる。
- ロックされたアカウントを解除する。
- パスワードを初期化する。
  - ただし初期化対象が管理者の場合、承認を必要とする。
  - 同様の通知を監査担当者へ送る。
- 上記の処理結果を記録する。
## 3. 例外だけの断片
ただし保守アカウントは対象外。
対象外とする。
同様とする。
## 4. 表による条件
| 項目 | 条件 | 動作 | 対象 |
| --- | --- | --- | --- |
| ログイン失敗 | 5回連続 | ロックする | 一般ユーザー |
| ログイン成功 | 成功時 | 失敗回数を0にする | アカウント |
| ロック解除 | 管理者承認済み | 解除する | ロック済みアカウント |
## 5. ヘッダなし表
| ログイン失敗 | 5回連続 | ロックする |
| ログイン成功 | 成功時 | 失敗回数を0にする |
## 6. note の適用範囲
監査ログの補足を以下に示す。
## 7. コードブロックはAST対象外
```python
def lock_account(user_id):
    return True
```
## 8. 長い段落
ログインに成功した場合、システムは最終ログイン日時を更新する。ログインに失敗した場合、システムは失敗回数を加算する。失敗回数が5回連続した場合、システムはアカウントをロックする。ただし管理者アカウントは対象外とする。
## 9. 見出し文脈が重要な短文
### パスワード変更
3回連続で失敗した場合、システムは警告を表示する。
上記の場合、通知を送信する。
"""


def test_pipeline_handles_boundary_and_context_document() -> None:
    pipeline = SampleExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text=build_boundary_source_text(),
    )
    warnings_by_fragment = {
        report.analysis_fragment_id: {issue.error_label for issue in report.warning_issues}
        for report in result.fragment_validation_reports
    }
    needs_context_by_fragment = {
        report.analysis_fragment_id: {issue.error_label for issue in report.needs_context}
        for report in result.fragment_validation_reports
    }
    fragment_by_id = {
        fragment.fragment_id: fragment
        for fragment in result.analysis_fragments
    }

    review_texts = {item.source_text for item in result.review_queue}
    fallback_by_text = {item.source_text: item for item in result.fallback_queue}

    assert "ただし管理者アカウントは対象外とする。" in review_texts
    assert "上記の場合、システムは監査ログを記録する。" in fallback_by_text
    assert "同様とする。" in fallback_by_text

    exception_only = fallback_by_text["ただし保守アカウントは対象外。"]
    assert "needs_previous_rule" in exception_only.reasons
    assert "needs_exception_scope" in exception_only.reasons
    assert (
        "context dependency detected"
        in warnings_by_fragment[exception_only.analysis_fragment_id]
    )

    headerless_table = fallback_by_text["ログイン失敗"]
    assert (
        "missing_table_header_context"
        in warnings_by_fragment[headerless_table.analysis_fragment_id]
    )

    note_fragment = fallback_by_text["注意: 上記の監査ログは90日保持する。"]
    assert "ambiguous_note_scope" in warnings_by_fragment[note_fragment.analysis_fragment_id]

    assert all("lock_account" not in fragment.text for fragment in result.analysis_fragments)

    nested_list_fragment = next(
        fragment
        for fragment in result.analysis_fragments
        if fragment.text == "ただし初期化対象が管理者の場合、承認を必要とする。"
    )
    assert fragment_by_id[nested_list_fragment.fragment_id].heading_path == [
        "認証仕様テスト文書",
        "2. 箇条書きの文脈継承",
    ]
    nested_block = next(
        block
        for block in result.document_blocks
        if block.block_id == nested_list_fragment.source_block_ids[0]
    )
    assert nested_block.parent_block_id is not None
    assert nested_block.depth == 1

    long_paragraph_fragments = [
        fragment.text
        for fragment in result.analysis_fragments
        if "最終ログイン日時を更新する。" in fragment.text
        or "失敗回数を加算する。" in fragment.text
        or "失敗回数が5回連続した場合、" in fragment.text
    ]
    assert long_paragraph_fragments == [
        "ログインに成功した場合、システムは最終ログイン日時を更新する。",
        "ログインに失敗した場合、システムは失敗回数を加算する。",
        "失敗回数が5回連続した場合、システムはアカウントをロックする。",
    ]

    heading_context_fragment = next(
        fragment
        for fragment in result.analysis_fragments
        if fragment.text == "上記の場合、通知を送信する。"
    )
    assert heading_context_fragment.heading_path == [
        "認証仕様テスト文書",
        "9. 見出し文脈が重要な短文",
        "パスワード変更",
    ]
    assert needs_context_by_fragment[heading_context_fragment.fragment_id] == {
        "needs_previous_reference"
    }


def test_boundary_document_builds_table_and_heading_context_graphs() -> None:
    source_text = build_boundary_source_text()
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(
        TEST_RESOURCES_DIR / "profiles" / "base_profile.json"
    )
    document_profile = profile_repository.load_document(
        TEST_RESOURCES_DIR / "profiles" / "domains" / "login_spec_profile.json"
    )
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=source_text)
    _, analysis_fragments = FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=base_profile,
        document_profile=document_profile,
    )
    concepts = ConceptRepository().load(
        TEST_RESOURCES_DIR / "concepts" / "login_concepts.json"
    )
    results = ResultRepository().load(
        TEST_RESOURCES_DIR / "results" / "default_results.json"
    )
    candidate_graph_service = CandidateGraphService()

    fragment_graph_pairs = [
        (
            fragment,
            candidate_graph_service.build(
                fragment=fragment,
                parsed=ParseService(backend="heuristic").parse(fragment),
                concepts=concepts,
                results=results,
                document_blocks=parse_result.blocks,
            ),
        )
        for fragment in analysis_fragments
    ]

    assert any(
        fragment.text == "5回連続"
        and any(
            slot.name == "table_header" and slot.value == "条件"
            for slot in graph.resolved_slots
        )
        for fragment, graph in fragment_graph_pairs
    )
    assert any(
        fragment.text == "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
        and any(
            evidence.evidence_type == "heading_context"
            for node in graph.nodes
            for evidence in node.evidences
        )
        for fragment, graph in fragment_graph_pairs
    )
