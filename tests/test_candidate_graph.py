from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment
from semantic_dsl_lab.models.result_type import ResultType
from semantic_dsl_lab.models.template import TemplateDefinition
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.repositories.result_repository import ResultRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository
from semantic_dsl_lab.services.candidate_graph_service import CandidateGraphService
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.parse_service import ParseService
from semantic_dsl_lab.services.template_match_service import TemplateMatchService
from tests.resource_paths import TEST_RESOURCES_DIR


def create_fragments(source_text: str) -> tuple[list[RawFragment], list[AnalysisFragment]]:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(
        TEST_RESOURCES_DIR / "profiles" / "base_profile.json"
    )
    document_profile = profile_repository.load_document(
        TEST_RESOURCES_DIR / "profiles" / "domains" / "login_spec_profile.json"
    )
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=source_text)
    return FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=base_profile,
        document_profile=document_profile,
    )


def test_candidate_graph_exposes_signals_and_resolved_slots() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
    )
    assert len(raw_fragments) == 2
    assert [fragment.text for fragment in raw_fragments] == [
        "ログイン失敗が5回連続した場合、",
        "システムはアカウントをロックする。",
    ]
    assert len(analysis_fragments) == 1
    concepts = ConceptRepository().load(
        TEST_RESOURCES_DIR / "concepts" / "login_concepts.json"
    )
    results = ResultRepository().load(
        TEST_RESOURCES_DIR / "results" / "default_results.json"
    )
    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=concepts,
        results=results,
    )
    assert any(signal.name == "has_consecutive" for signal in graph.signals)
    assert any(slot.name == "count" and slot.value == "5" for slot in graph.resolved_slots)
    assert any(
        slot.name == "event_action" and slot.value == "C_LOGIN"
        for slot in graph.resolved_slots
    )
    assert any(
        evidence.source_fragment_id == "AF-0001"
        and evidence.source_block_id == "B-001"
        and evidence.evidence_type == "fragment_text"
        for node in graph.nodes
        for evidence in node.evidences
    )


def test_template_match_result_exposes_reasons_and_bindings() -> None:
    _, analysis_fragments = create_fragments(
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
    )
    concepts = ConceptRepository().load(
        TEST_RESOURCES_DIR / "concepts" / "login_concepts.json"
    )
    results = ResultRepository().load(
        TEST_RESOURCES_DIR / "results" / "default_results.json"
    )
    templates = TemplateRepository().load(
        TEST_RESOURCES_DIR / "templates" / "default_templates.json"
    )
    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=concepts,
        results=results,
    )
    match_result = TemplateMatchService().match(graph, templates)
    assert match_result.matched is True
    assert match_result.template_id == "T001"
    assert "consecutive condition detected" in match_result.reasons
    assert any(
        binding.name == "count" and binding.value == "5"
        for binding in match_result.bindings
    )
    assert any(
        candidate.template_id == "T001" and candidate.matched
        for candidate in match_result.candidate_scores
    )
    assert any(
        candidate.template_id == "T003" and not candidate.matched
        for candidate in match_result.candidate_scores
    )
    assert any(
        candidate.template_id == "T003"
        and "ただし書きが検出できない" in candidate.missing_requirements
        for candidate in match_result.candidate_scores
    )


def test_candidate_graph_exposes_table_header_context_slots() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(
        TEST_RESOURCES_DIR / "profiles" / "base_profile.json"
    )
    document_profile = profile_repository.load_document(
        TEST_RESOURCES_DIR / "profiles" / "domains" / "login_spec_profile.json"
    )
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text="| 操作 | 値 |\n| --- | --- |\n| ログイン | 5 |\n",
    )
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

    value_fragment = next(fragment for fragment in analysis_fragments if fragment.text == "5")
    graph = CandidateGraphService().build(
        fragment=value_fragment,
        parsed=ParseService(backend="heuristic").parse(value_fragment),
        concepts=concepts,
        results=results,
        document_blocks=parse_result.blocks,
    )

    assert any(signal.name == "has_table_header_context" for signal in graph.signals)
    assert any(slot.name == "table_header" and slot.value == "値" for slot in graph.resolved_slots)
    assert any(slot.name == "column_header" and slot.value == "値" for slot in graph.resolved_slots)
    assert any(
        slot.name == "table_row_context" and slot.value == "ログイン"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "row_header" and slot.value == "ログイン"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "table_cell_context" and slot.value == "5"
        for slot in graph.resolved_slots
    )
    assert any(
        evidence.evidence_type == "table_header_context"
        for node in graph.nodes
        for evidence in node.evidences
    )


def test_default_templates_do_not_emit_set_or_clear() -> None:
    templates = TemplateRepository().load(
        TEST_RESOURCES_DIR / "templates" / "default_templates.json"
    )

    assert all(template.output_op not in {"SET", "CLEAR"} for template in templates)


def test_candidate_graph_matches_normalized_concept_aliases() -> None:
    _, analysis_fragments = create_fragments("トークンを共有しないでください。")

    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=[
            Concept(
                concept_id="C_TOKEN",
                type="entity",
                canonical_name="token",
                aliases=[],
            )
        ],
        results=[],
    )

    assert any(node.concept_id == "C_TOKEN" and node.surface == "トークン" for node in graph.nodes)


def test_candidate_graph_bridges_result_surface_to_action_and_result() -> None:
    _, analysis_fragments = create_fragments("revoked された token は無効とする。")

    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=[
            Concept(
                concept_id="C_REVOKE",
                type="action",
                canonical_name="取り消す",
                aliases=[],
            )
        ],
        results=[
            ResultType(
                result_id="RESULT_CANCELLED",
                canonical_name="取消",
                aliases=[],
            )
        ],
    )

    assert any(
        slot.name == "event_result" and slot.value == "RESULT_CANCELLED"
        for slot in graph.resolved_slots
    )
    assert any(slot.name == "action" and slot.value == "C_REVOKE" for slot in graph.resolved_slots)


def test_candidate_graph_extracts_modifier_slots_and_template_match_keeps_optional_bindings(
) -> None:
    _, analysis_fragments = create_fragments("コードで認証資格情報を安全に使用することが望ましい。")

    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=[
            Concept(concept_id="C_CODE", type="modifier", canonical_name="コード", aliases=[]),
            Concept(
                concept_id="C_SAFELY",
                type="modifier",
                canonical_name="安全",
                aliases=[],
            ),
        ],
        results=[],
    )
    template = TemplateDefinition(
        template_id="T-MOD-001",
        name="modifier aware should",
        output_op="SHOULD",
        constraints=[],
        required_bindings=[],
        optional_bindings=["medium", "manner"],
    )

    match_result = TemplateMatchService().match(graph, [template])

    assert any(
        slot.name == "medium" and slot.value == "C_CODE" and slot.source_text == "コードで"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "manner"
        and slot.value == "C_SAFELY"
        and slot.source_text == "安全に"
        for slot in graph.resolved_slots
    )
    assert any(
        binding.name == "medium"
        and binding.value == "C_CODE"
        and binding.source_text == "コードで"
        for binding in match_result.bindings
    )
    assert any(
        binding.name == "manner"
        and binding.value == "C_SAFELY"
        and binding.source_text == "安全に"
        for binding in match_result.bindings
    )


def test_candidate_graph_extracts_broader_fixed_modifier_slots() -> None:
    _, analysis_fragments = create_fragments(
        "API経由で管理画面でサーバー上の資格情報を定期的に暗号化して更新する。"
    )

    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=[
            Concept(concept_id="C_API", type="modifier", canonical_name="API", aliases=[]),
            Concept(
                concept_id="C_ADMIN_SCREEN",
                type="modifier",
                canonical_name="管理画面",
                aliases=[],
            ),
            Concept(
                concept_id="C_SERVER",
                type="modifier",
                canonical_name="サーバー",
                aliases=[],
            ),
            Concept(
                concept_id="C_PERIODICALLY",
                type="modifier",
                canonical_name="定期実行",
                aliases=[],
            ),
            Concept(
                concept_id="C_ENCRYPT",
                type="modifier",
                canonical_name="暗号化",
                aliases=[],
            ),
        ],
        results=[],
    )

    assert any(slot.name == "via" and slot.value == "C_API" for slot in graph.resolved_slots)
    assert any(
        slot.name == "interface" and slot.value == "C_ADMIN_SCREEN"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "location" and slot.value == "C_SERVER"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "frequency" and slot.value == "C_PERIODICALLY"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "constraint" and slot.value == "C_ENCRYPT"
        for slot in graph.resolved_slots
    )


def test_candidate_graph_extracts_dynamic_modifier_slots_from_known_surfaces() -> None:
    _, analysis_fragments = create_fragments(
        "障害の場合に監査のために資格情報に対して保存後にログイン前に確認する。"
    )

    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=[
            Concept(
                concept_id="C_INCIDENT",
                type="event",
                canonical_name="障害",
                aliases=[],
            ),
            Concept(
                concept_id="C_AUDIT",
                type="modifier",
                canonical_name="監査",
                aliases=[],
            ),
            Concept(
                concept_id="C_CREDENTIAL",
                type="entity",
                canonical_name="資格情報",
                aliases=[],
            ),
            Concept(
                concept_id="C_STORE",
                type="action",
                canonical_name="保存",
                aliases=[],
            ),
            Concept(
                concept_id="C_LOGIN",
                type="action",
                canonical_name="ログイン",
                aliases=[],
            ),
        ],
        results=[],
    )

    assert any(
        slot.name == "condition" and slot.value == "C_INCIDENT"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "purpose" and slot.value == "C_AUDIT"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "scope" and slot.value == "C_CREDENTIAL"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "sequence" and slot.value == "C_STORE"
        for slot in graph.resolved_slots
    )
    assert any(
        slot.name == "timing" and slot.value == "C_LOGIN"
        for slot in graph.resolved_slots
    )


def test_candidate_graph_does_not_emit_unknown_fixed_modifier_concepts() -> None:
    _, analysis_fragments = create_fragments("コードで認証資格情報を安全に使用することが望ましい。")

    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed=ParseService(backend="heuristic").parse(analysis_fragments[0]),
        concepts=[],
        results=[],
    )

    assert not any(slot.name == "medium" for slot in graph.resolved_slots)
    assert not any(slot.name == "manner" for slot in graph.resolved_slots)
    assert "unresolved_modifier_concept:C_CODE" in graph.unresolved
    assert "unresolved_modifier_concept:C_SAFELY" in graph.unresolved
