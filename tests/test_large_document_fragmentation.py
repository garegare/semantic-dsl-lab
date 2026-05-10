from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.repositories.result_repository import ResultRepository
from semantic_dsl_lab.services.candidate_graph_service import CandidateGraphService
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.parse_service import ParseService
from tests.resource_paths import TEST_RESOURCES_DIR
from tests.sample_pipeline import SampleExtractionPipeline


def build_large_source_text() -> str:
    headings = [f"## ログイン章{i}" for i in range(1, 6)]
    paragraphs: list[str] = []
    for index in range(1, 21):
        if index % 5 == 1:
            paragraphs.append(
                f"ログイン失敗が{index + 2}回連続した場合、システムはアカウントをロックする。"
            )
        elif index % 5 == 2:
            paragraphs.append("上記の場合、管理者が承認する。")
        elif index % 5 == 3:
            paragraphs.append("同様とする。")
        elif index % 5 == 4:
            paragraphs.append("ただし管理者アカウントはロック対象外とする。")
        else:
            paragraphs.append("対象外データは手動で確認する。")

    list_items: list[str] = []
    for index in range(1, 21):
        if index % 4 == 1:
            list_items.append(
                f"- ログイン失敗が{index}回連続した場合、システムはアカウントをロックする。"
            )
        elif index % 4 == 2:
            list_items.append("- 上記の記録を監査ログに残す。")
        elif index % 4 == 3:
            list_items.append("- 同様の通知を管理者へ送る。")
        else:
            list_items.append("- ただし管理者アカウントは対象外とする。")

    tables = [
        (
            "| 項目 | 値 | 対象 |\n"
            "| --- | --- | --- |\n"
            "| 失敗回数 | 5 | 一般ユーザー |\n"
            "| 通知 | 必須 | 上記 |"
        ),
        (
            "| 操作 | 条件 | 備考 |\n"
            "| --- | --- | --- |\n"
            "| ログイン | 同様 | 対象外を除く |\n"
            "| ロック解除 | ただし管理者のみ | 手動 |"
        ),
    ]
    notes = [
        "> 注意: 上記の監査ログは90日保持する。",
        "> ただし障害対応時は対象外とする。",
    ]

    sections: list[str] = []
    for index, heading in enumerate(headings):
        start = index * 4
        end = start + 4
        sections.append("\n\n".join([heading, *paragraphs[start:end], *list_items[start:end]]))

    return "\n\n".join([*sections, *tables, *notes])


def test_pipeline_handles_large_document_fragmentation() -> None:
    pipeline = SampleExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text=build_large_source_text(),
    )

    assert len(result.document_blocks) >= 70
    assert len(result.analysis_fragments) >= 50
    assert len(result.rules) >= 1
    assert len(result.fallback_queue) >= 1
    assert len(result.review_queue) >= 1
    assert any(fragment.heading_path for fragment in result.analysis_fragments)


def test_large_document_can_build_candidate_graph_with_table_header_context() -> None:
    source_text = build_large_source_text()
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

    graphs_with_table_header = [
        candidate_graph_service.build(
            fragment=fragment,
            parsed=ParseService(backend="heuristic").parse(fragment),
            concepts=concepts,
            results=results,
            document_blocks=parse_result.blocks,
        )
        for fragment in analysis_fragments
    ]

    assert any(
        any(slot.name == "table_header" and slot.value == "値" for slot in graph.resolved_slots)
        for graph in graphs_with_table_header
    )
