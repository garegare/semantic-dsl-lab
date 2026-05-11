import pytest

from semantic_dsl_lab.models.ast import ConsecutiveNode, CountNode, ExceptNode, TargetNode, WhenNode
from semantic_dsl_lab.models.candidate_graph import CandidateGraph, CandidateSignal, ResolvedSlot
from semantic_dsl_lab.models.link import Link
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode, SpecKnowledgeSummary
from semantic_dsl_lab.models.template import TemplateBinding, TemplateMatchResult
from tests.sample_pipeline import SampleExtractionPipeline


def build_sample_pipeline() -> SampleExtractionPipeline:
    return SampleExtractionPipeline()


def test_pipeline_extracts_login_rule() -> None:
    expected_dsl = (
        "WHEN(COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5), "
        "SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT))"
    )
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
    )
    assert len(result.rules) == 1
    assert result.document_parse_result is not None
    assert result.document_blocks[0].block_type == "paragraph"
    warning_labels = [
        issue.error_label
        for issue in result.document_block_validation_reports[0].warning_issues
    ]
    assert warning_labels == ["missing_heading_context"]
    assert result.rules[0].dsl == expected_dsl
    assert result.rules[0].ast.provenance.source_fragment_id == "AF-0001"
    assert result.rules[0].ast.provenance.source_block_id == "B-001"
    assert result.rules[0].ast.provenance.span is not None
    when_node = result.rules[0].ast
    assert isinstance(when_node, WhenNode)
    assert isinstance(when_node.condition, CountNode)
    assert isinstance(when_node.condition.target, ConsecutiveNode)
    assert when_node.condition.provenance.source_fragment_id == "AF-0001"
    assert when_node.condition.provenance.source_block_id == "B-001"
    assert when_node.condition.provenance.span is not None
    assert when_node.condition.target.target.provenance.evidence_refs
    assert when_node.rule.provenance.source_fragment_id == "AF-0001"
    assert result.review_items[0].generated_text.startswith("ログインが5回連続で失敗した場合")
    assert result.review_items[0].template_match_summary.selected_template_id == "T001"
    assert result.review_items[0].template_match_summary.selected_summary.startswith("T001 を採用")
    assert any(
        candidate.template_id == "T001" and candidate.status == "selected"
        for candidate in result.review_items[0].template_match_summary.candidates
    )
    assert any(
        binding.startswith("count=5")
        for binding in result.review_items[0].template_match_summary.binding_summaries
    )
    assert "AF-0001" in result.parse_traces[0].fragment_ids
    assert "F-0001" in result.parse_traces[0].fragment_ids
    assert "B-001" in result.parse_traces[0].block_ids
    assert "R-001 uses C_LOGIN as condition.event.action" in result.parse_traces[0].link_summary
    assert "R-001 derived_from AF-0001" in result.review_items[0].link_summary
    assert any(
        line
        == (
            "fragment_split:F-0001:rule=BP-002:effect=split_after_condition_clause:"
            "boundary=16:priority=40:confidence=0.90"
        )
        for line in result.parse_traces[0].decision_log
    )
    assert result.fragment_validation_reports[0].analysis_fragment_id == "AF-0001"
    assert result.fragment_validation_reports[0].sufficient_for_ast is True
    assert result.review_items[0].heading_path == []
    assert result.review_items[0].block_type == "paragraph"
    assert {"S1", "AF-0001", "B-001"} <= set(result.rules[0].source_refs)
    assert result.rules[0].stage1_link_ids


def test_pipeline_exposes_fragment_validation_for_exception_clause() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ただし管理者アカウントはロック対象外とする。",
    )

    assert result.fragment_validation_reports[0].sufficient_for_ast is True
    assert "needs_previous_rule" in [
        issue.error_label for issue in result.fragment_validation_reports[0].needs_context
    ]
    assert result.fragment_validation_reports[0].blocking_issues == []
    assert "context dependency detected" in [
        issue.error_label for issue in result.fragment_validation_reports[0].warning_issues
    ]
    assert any(
        line == "fragment_validation:AF-0001:needs_context=needs_previous_rule"
        for line in result.parse_traces[0].decision_log
    )
    assert any(
        line == "fragment_validation:AF-0001:warning_issue=context dependency detected"
        for line in result.parse_traces[0].decision_log
    )
    assert any(
        line == "fragment_validation:AF-0001:warning_issue=unresolved_exception_scope"
        for line in result.parse_traces[0].decision_log
    )


def test_pipeline_populates_review_and_fallback_queues() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ただし管理者アカウントはロック対象外とする。不明な文です。",
    )

    assert any(item.queue_type == "review" for item in result.review_queue)
    assert any(item.queue_type == "fallback" for item in result.fallback_queue)
    assert any(item.review_id is not None for item in result.review_queue)
    assert any("ast_build_failed" in item.reasons for item in result.fallback_queue)


def test_pipeline_builds_stage1_links_for_rule_traceability() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
    )

    assert any(
        link.from_id == "R-001"
        and link.to_type == "analysis_fragment"
        and link.to_id == "AF-0001"
        and link.role == "derived_from"
        for link in result.links
    )
    assert any(
        link.from_id == "R-001"
        and link.to_type == "raw_fragment"
        and link.to_id == "F-0001"
        and link.role == "source_fragment"
        for link in result.links
    )
    assert any(
        link.from_id == "R-001"
        and link.to_type == "document_block"
        and link.to_id == "B-001"
        and link.role == "source_block"
        for link in result.links
    )
    assert any(
        link.from_id == "R-001"
        and link.to_type == "concept"
        and link.to_id == "C_LOGIN"
        and link.role == "condition.event.action"
        for link in result.links
    )
    assert any(
        link.from_id == "R-001"
        and link.status == "confirmed"
        and link.confidence == 1.0
        for link in result.links
    )
    assert all(
        link.to_id.startswith("C_")
        for link in result.links
        if link.to_type == "concept"
    )


def test_pipeline_builds_rule_relation_candidates() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text=(
            "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
            "ただし管理者アカウントは対象外とする。"
            "上記の場合、管理者はアカウントをロック解除できる。"
            "同様とする場合、管理者はアカウントをロック解除できる。"
        ),
    )

    assert any(
        link.from_id == "R-002"
        and link.to_type == "rule"
        and link.to_id == "R-001"
        and link.role == "exception_of"
        and link.status == "candidate"
        and link.confidence >= 0.72
        for link in result.links
    )
    assert any(
        link.from_id == "R-003"
        and link.to_type == "rule"
        and link.to_id == "R-002"
        and link.role == "refers_to"
        and link.status == "needs_review"
        for link in result.links
    )
    assert any(
        link.from_id == "R-004"
        and link.to_type == "rule"
        and link.to_id == "R-003"
        and link.role == "same_as"
        and link.status == "needs_review"
        for link in result.links
    )
    assert any(
        summary.startswith("R-002 candidate exception_of R-001 confidence=")
        for summary in result.parse_traces[1].link_summary
    )
    assert any(
        summary.startswith("R-003 needs_review refers_to R-002 confidence=")
        for summary in result.review_items[2].link_summary
    )
    assert any(
        summary.startswith("R-002 candidate exception_of R-001 confidence=")
        for summary in result.parse_traces[1].link_review_summary
    )
    assert result.review_items[1].related_link_review_ids
    assert any(
        item.review_id in result.review_items[1].related_link_review_ids
        and item.link_id.startswith("L-R-002-EXCEPTION_OF-")
        for item in result.link_review_items
    )


def test_pipeline_exposes_spec_knowledge_review_link_for_rationale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pipeline = build_sample_pipeline()
    rationale_fragment_id = "AF-0009"

    def fake_build(
        **kwargs: object,
    ) -> tuple[list[SpecKnowledgeNode], SpecKnowledgeSummary, list[Link]]:
        return (
            [
                SpecKnowledgeNode(
                    node_id="SKN-0009",
                    fragment_id=rationale_fragment_id,
                    source_text="この制約は漏洩防止のためである。",
                    kind="rationale",
                    structure={"type": "rationale", "explains": ["SKN-0001"]},
                    review_reasons=["spec_knowledge_link_requires_review"],
                    needs_review=True,
                )
            ],
            SpecKnowledgeSummary(nodes_total=1, rationale_nodes=1, needs_review_nodes=1),
            [
                Link(
                    link_id="L-SKN-0009-EXPLAINS-01",
                    from_type="spec_knowledge",
                    from_id="SKN-0009",
                    to_type="spec_knowledge",
                    to_id="SKN-0001",
                    role="explains",
                    status="candidate",
                    source="heuristic",
                )
            ],
        )

    monkeypatch.setattr(pipeline.spec_knowledge_index_service, "build", fake_build)
    result = pipeline.extract(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
    )

    assert result.spec_knowledge_nodes[0].kind == "rationale"
    assert any(
        link.from_type == "spec_knowledge"
        and link.to_type == "spec_knowledge"
        and link.role == "explains"
        and link.status == "candidate"
        for link in result.links
    )
    assert any(
        item.from_type == "spec_knowledge"
        and item.to_type == "spec_knowledge"
        and item.role == "explains"
        for item in result.link_review_items
    )
    rationale_review_fragment_id = result.spec_knowledge_nodes[0].fragment_id
    assert any(
        item.analysis_fragment_id
        == rationale_review_fragment_id
        and "spec_knowledge_link_requires_review" in item.reasons
        for item in result.review_queue
    )


def test_pipeline_exposes_link_review_items_for_stage2_candidates() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text=(
            "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
            "ただし管理者アカウントは対象外とする。"
        ),
    )

    assert any(
        item.link_id == "L-R-002-EXCEPTION_OF-R-001"
        and item.review_status == "pending"
        and item.status == "candidate"
        for item in result.link_review_items
    )


def test_pipeline_relation_candidates_can_include_non_previous_rule() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text=(
            "## ログイン仕様\n"
            "ログイン失敗が5回連続した場合、システムはアカウントをロックする。\n"
            "管理者はアカウントをロック解除できる。\n"
            "ただし管理者アカウントは対象外とする。"
        ),
    )

    exception_candidates = [
        link
        for link in result.links
        if link.from_id == "R-003" and link.to_type == "rule" and link.role == "exception_of"
    ]
    assert {link.to_id for link in exception_candidates} >= {"R-001", "R-002"}
    assert all(link.status == "candidate" for link in exception_candidates)


def test_pipeline_exception_and_update_nodes_keep_child_provenance() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text=(
            "ただし管理者アカウントは対象外とする。"
            "ログインに成功した場合、システムは最終ログイン日時を更新する。"
        ),
    )

    exception_node = result.rules[0].ast
    update_when_node = result.rules[1].ast
    assert isinstance(exception_node, ExceptNode)
    assert isinstance(exception_node.target, TargetNode)
    assert isinstance(update_when_node, WhenNode)
    assert exception_node.provenance.source_fragment_id == "AF-0001"
    assert exception_node.target.provenance.source_block_id == "B-001"
    assert exception_node.target.provenance.span is not None
    assert update_when_node.condition.provenance.source_fragment_id == "AF-0002"
    assert update_when_node.rule.provenance.source_block_id == "B-001"
    assert update_when_node.rule.provenance.evidence_refs


def test_pipeline_extracts_conditional_prohibition_rule() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ログインに成功した場合、システムはアカウントをロックしてはならない。",
    )

    assert result.rules[0].dsl == (
        "WHEN(EVENT(C_LOGIN, RESULT_SUCCESS), MUST_NOT(C_SYSTEM, C_LOCK, C_ACCOUNT))"
    )
    assert result.rules[0].generated_text.endswith("ロックしてはならない。")
    assert result.review_items[0].template_match_summary.selected_template_id == "T006"


def test_pipeline_extracts_failure_update_rule() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ログインに失敗した場合、システムは最終ログイン日時を更新する。",
    )

    assert result.rules[0].dsl == (
        "WHEN(EVENT(C_LOGIN, RESULT_FAILURE), UPDATE(C_SYSTEM, C_LAST_LOGIN_AT, C_ACCOUNT))"
    )
    assert result.review_items[0].template_match_summary.selected_template_id == "T008"
    assert result.rules[0].generated_text.startswith("ログインに失敗した場合、")


def test_pipeline_extracts_should_rule() -> None:
    pipeline = build_sample_pipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="管理者はアカウントをロック解除することが望ましい。",
    )

    assert result.rules[0].dsl == "SHOULD(C_ADMIN, C_UNLOCK, C_ACCOUNT)"
    assert result.rules[0].generated_text.endswith("することが望ましい。")
    assert result.review_items[0].template_match_summary.selected_template_id == "T007"


def test_pipeline_extracts_should_rule_with_modifiers() -> None:
    pipeline = build_sample_pipeline()

    class StubCandidateGraphService:
        def build(self, *args: object, **kwargs: object) -> CandidateGraph:
            return CandidateGraph(
                graph_id="CG-AF-001",
                fragment_id="AF-001",
                text="コードで認証資格情報を安全に使用することが望ましい。",
                resolved_slots=[
                    ResolvedSlot(name="actor", value="C_IMPLICIT_ACTOR", source="heuristic"),
                    ResolvedSlot(name="action", value="C_USE", source="dictionary"),
                    ResolvedSlot(name="object", value="C_CREDENTIAL", source="dictionary"),
                    ResolvedSlot(
                        name="medium",
                        value="C_CODE",
                        source="surface_rule",
                        source_text="コードで",
                        evidence_refs=["surface_rule:medium=C_CODE:コードで"],
                    ),
                    ResolvedSlot(
                        name="manner",
                        value="C_SAFELY",
                        source="surface_rule",
                        source_text="安全に",
                        evidence_refs=["surface_rule:manner=C_SAFELY:安全に"],
                    ),
                    ResolvedSlot(name="rule_op", value="SHOULD", source="surface_rule"),
                ],
                signals=[CandidateSignal(name="has_recommendation", source="surface_rule")],
            )

    pipeline.candidate_graph_service = StubCandidateGraphService()  # type: ignore[assignment]

    result = pipeline.extract(
        source_ref="S1",
        source_text="コードで認証資格情報を安全に使用することが望ましい。",
    )

    assert result.rules[0].dsl == (
        "SHOULD(C_IMPLICIT_ACTOR, C_USE, C_CREDENTIAL, "
        "modifiers=[medium=C_CODE, manner=C_SAFELY])"
    )
    assert result.rules[0].generated_text.startswith("コードで、安全に、")
    assert any(
        binding == "medium=C_CODE (surface_rule, score=0.00)"
        for binding in result.review_items[0].template_match_summary.binding_summaries
    )
    assert any(
        link.role == "modifier.medium" and link.to_id == "C_CODE"
        for link in result.links
    )
    assert any(
        link.role == "modifier.manner" and link.to_id == "C_SAFELY"
        for link in result.links
    )


def test_pipeline_marks_unknown_modifier_concept_as_unresolved_review() -> None:
    pipeline = build_sample_pipeline()

    class StubCandidateGraphService:
        def build(self, *args: object, **kwargs: object) -> CandidateGraph:
            return CandidateGraph(
                graph_id="CG-AF-001",
                fragment_id="AF-001",
                text="API経由で資格情報を使用することが望ましい。",
                resolved_slots=[
                    ResolvedSlot(name="actor", value="C_IMPLICIT_ACTOR", source="heuristic"),
                    ResolvedSlot(name="action", value="C_USE", source="dictionary"),
                    ResolvedSlot(name="object", value="C_CREDENTIAL", source="dictionary"),
                    ResolvedSlot(name="rule_op", value="SHOULD", source="surface_rule"),
                ],
                signals=[CandidateSignal(name="has_recommendation", source="surface_rule")],
                unresolved=["unresolved_modifier_concept:C_API"],
            )

    pipeline.candidate_graph_service = StubCandidateGraphService()  # type: ignore[assignment]

    result = pipeline.extract(
        source_ref="S1",
        source_text="API経由で資格情報を使用することが望ましい。",
    )

    assert result.rules[0].dsl == "SHOULD(C_IMPLICIT_ACTOR, C_USE, C_CREDENTIAL)"
    assert "unresolved_modifier_concept:C_API" in result.rules[0].unresolved
    assert result.rules[0].status == "needs_review"


def test_pipeline_marks_t009_as_experimental_review() -> None:
    pipeline = build_sample_pipeline()

    class StubCandidateGraphService:
        def build(self, *args: object, **kwargs: object) -> CandidateGraph:
            return CandidateGraph(
                graph_id="CG-AF-001",
                fragment_id="AF-001",
                text="5",
                resolved_slots=[
                    ResolvedSlot(
                        name="table_header",
                        value="条件",
                        source="table_header",
                        score=0.8,
                        evidence_refs=["table_header:条件"],
                    ),
                    ResolvedSlot(
                        name="event_action",
                        value="C_LOGIN",
                        source="table_row",
                        score=0.6,
                        evidence_refs=["table_row_context:ログイン失敗"],
                    ),
                    ResolvedSlot(
                        name="event_result",
                        value="RESULT_FAILURE",
                        source="table_row",
                        score=0.6,
                        evidence_refs=["table_row_context:ログイン失敗"],
                    ),
                    ResolvedSlot(
                        name="actor",
                        value="C_SYSTEM",
                        source="table_row",
                        score=0.6,
                        evidence_refs=["table_row_context:システム"],
                    ),
                    ResolvedSlot(
                        name="action",
                        value="C_LOCK",
                        source="table_row",
                        score=0.6,
                        evidence_refs=["table_row_context:ロック"],
                    ),
                    ResolvedSlot(
                        name="object",
                        value="C_ACCOUNT",
                        source="table_row",
                        score=0.6,
                        evidence_refs=["table_row_context:アカウント"],
                    ),
                    ResolvedSlot(
                        name="table_row_context",
                        value="ログイン失敗 | システムはアカウントをロックする",
                        source="table_row",
                        score=0.55,
                        evidence_refs=[
                            "table_row_context:ログイン失敗 | システムはアカウントをロックする"
                        ],
                    ),
                    ResolvedSlot(
                        name="table_cell_context",
                        value="5",
                        source="table_cell",
                        score=0.7,
                        evidence_refs=["table_cell_context:5"],
                    ),
                ],
                signals=[
                    CandidateSignal(name="has_table_condition", source="table_header"),
                ],
            )

    class StubTemplateMatchService:
        def match(
            self,
            candidate_graph: CandidateGraph,
            templates: list[object],
        ) -> TemplateMatchResult:
            return TemplateMatchResult(
                template_id="T009",
                matched=True,
                score=0.75,
                reasons=["table-derived condition detected"],
                bindings=[
                    TemplateBinding(
                        name="table_header",
                        value="条件",
                        source="table_header",
                        score=0.8,
                    ),
                    TemplateBinding(name="event_action", value="C_LOGIN", source="table_row"),
                    TemplateBinding(
                        name="event_result",
                        value="RESULT_FAILURE",
                        source="table_row",
                    ),
                    TemplateBinding(name="actor", value="C_SYSTEM", source="table_row"),
                    TemplateBinding(name="action", value="C_LOCK", source="table_row"),
                    TemplateBinding(name="object", value="C_ACCOUNT", source="table_row"),
                ],
            )

    pipeline.candidate_graph_service = StubCandidateGraphService()  # type: ignore[assignment]
    pipeline.template_match_service = StubTemplateMatchService()  # type: ignore[assignment]

    result = pipeline.extract(
        source_ref="S1",
        source_text="| 条件 |\n| --- |\n| 5 |\n",
    )

    assert result.rules[0].confidence <= 0.7
    assert "experimental_table_template" in result.rules[0].unresolved
    assert result.rules[0].status == "needs_review"
    assert any(item.review_id == result.review_items[0].review_id for item in result.review_queue)
    assert any(
        "experimental_template_requires_review" in item.reasons
        for item in result.review_queue
    )
    assert result.review_items[0].template_match_summary.selected_template_id == "T009"
