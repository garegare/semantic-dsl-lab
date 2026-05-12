from semantic_dsl_lab.models.ast import AstModifier, ShouldNode
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.engine_policy import SpecKnowledgePolicy
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment, Span
from semantic_dsl_lab.models.link import Link
from semantic_dsl_lab.models.review import QueueItem
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.services.spec_knowledge_index_service import SpecKnowledgeIndexService


def test_spec_knowledge_index_builds_rule_glossary_rationale_and_unresolved_nodes() -> None:
    raw_fragments = [
        RawFragment(
            fragment_id="F-0001",
            source_ref="S1",
            text="コードで認証資格情報を安全に使用することが望ましい。",
            span=Span(start=0, end=24),
            document_profile_id="DP-1",
            base_profile_version="v1",
            source_block_id="B-001",
        ),
        RawFragment(
            fragment_id="F-0002",
            source_ref="S1",
            text="認証資格情報とは、APIやシステム認証に使用する秘密情報を指す。",
            span=Span(start=25, end=54),
            document_profile_id="DP-1",
            base_profile_version="v1",
            source_block_id="B-002",
        ),
        RawFragment(
            fragment_id="F-0003",
            source_ref="S1",
            text="この制約は漏洩防止のためである。",
            span=Span(start=55, end=71),
            document_profile_id="DP-1",
            base_profile_version="v1",
            source_block_id="B-003",
        ),
        RawFragment(
            fragment_id="F-0004",
            source_ref="S1",
            text="IAM の扱いは要確認。",
            span=Span(start=72, end=84),
            document_profile_id="DP-1",
            base_profile_version="v1",
            source_block_id="B-004",
        ),
    ]
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-0001",
            source_ref="S1",
            text=raw_fragments[0].text,
            raw_fragment_ids=["F-0001"],
            source_block_ids=["B-001"],
        ),
        AnalysisFragment(
            fragment_id="AF-0002",
            source_ref="S1",
            text=raw_fragments[1].text,
            raw_fragment_ids=["F-0002"],
            source_block_ids=["B-002"],
        ),
        AnalysisFragment(
            fragment_id="AF-0003",
            source_ref="S1",
            text=raw_fragments[2].text,
            raw_fragment_ids=["F-0003"],
            source_block_ids=["B-003"],
        ),
        AnalysisFragment(
            fragment_id="AF-0004",
            source_ref="S1",
            text=raw_fragments[3].text,
            raw_fragment_ids=["F-0004"],
            source_block_ids=["B-004"],
        ),
    ]
    rule = Rule(
        rule_id="R-001",
        source_ref="S1",
        source_text=analysis_fragments[0].text,
        fragment_id="AF-0001",
        ast_id="AST-AF-0001",
        ast_key="ASTKEY-1",
        ast=ShouldNode(
            op="SHOULD",
            ast_id="AST-AF-0001",
            ast_key="ASTKEY-1",
            actor="C_SYSTEM",
            action="C_USE",
            object="C_CREDENTIAL",
            modifiers=[
                AstModifier(kind="medium", value="C_CODE", source_text="コードで"),
                AstModifier(kind="manner", value="C_SAFELY", source_text="安全に"),
            ],
        ),
        confidence=0.93,
        status="draft",
    )
    links = [
        Link(
            link_id="L-R-001-01",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_SYSTEM",
            role="actor",
        ),
        Link(
            link_id="L-R-001-02",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_USE",
            role="action",
        ),
        Link(
            link_id="L-R-001-03",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_CREDENTIAL",
            role="object",
        ),
        Link(
            link_id="L-R-001-04",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_CODE",
            role="modifier.medium",
        ),
        Link(
            link_id="L-R-001-05",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_SAFELY",
            role="modifier.manner",
        ),
    ]
    concepts = [
        Concept(
            concept_id="C_CREDENTIAL",
            type="entity",
            canonical_name="認証資格情報",
            aliases=["API資格情報", "credential"],
        ),
    ]

    nodes, summary, review_links = SpecKnowledgeIndexService().build(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        fragment_validation_reports=[],
        rules=[rule],
        links=links,
        fallback_queue=[],
        review_queue=[
            QueueItem(
                queue_id="RQ-001",
                queue_type="review",
                analysis_fragment_id="AF-0004",
                source_text=analysis_fragments[3].text,
                reasons=["requires_human_confirmation"],
                status="ready",
            )
        ],
        concepts=concepts,
    )

    assert [node.kind for node in nodes] == ["rule", "glossary", "rationale", "unresolved"]

    rule_node = nodes[0]
    assert rule_node.structure == {
        "type": "ast",
        "rule_id": "R-001",
        "ast_id": "AST-AF-0001",
        "ast_key": "ASTKEY-1",
    }
    assert rule_node.concept_ids == ["C_CREDENTIAL", "C_SYSTEM", "C_USE"]
    assert rule_node.modifier_ids == ["C_CODE", "C_SAFELY"]

    glossary_node = nodes[1]
    assert glossary_node.structure is not None
    assert glossary_node.structure["type"] == "definition"
    assert glossary_node.structure["term"] == "認証資格情報"
    assert glossary_node.structure["subject"] == "C_CREDENTIAL"
    assert glossary_node.structure["subject_candidates"] == []
    assert glossary_node.concept_ids == ["C_CREDENTIAL"]
    assert glossary_node.needs_review is False

    rationale_node = nodes[2]
    assert rationale_node.structure is not None
    assert rationale_node.structure["type"] == "rationale"
    assert rationale_node.structure["explains"] == []
    assert rationale_node.links == []

    unresolved_node = nodes[3]
    assert unresolved_node.structure is not None
    assert unresolved_node.structure["type"] == "question"
    assert unresolved_node.needs_review is True
    assert "requires_human_confirmation" in unresolved_node.review_reasons

    assert review_links == []
    assert summary.nodes_total == 4
    assert summary.rule_nodes == 1
    assert summary.glossary_nodes == 1
    assert summary.rationale_nodes == 1
    assert summary.unresolved_nodes == 1
    assert summary.nodes_with_ast == 1
    assert summary.nodes_without_ast == 3
    assert summary.needs_review_nodes == 1


def test_spec_knowledge_index_exposes_rationale_review_link_when_adjacent_to_rule() -> None:
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-0001",
            source_ref="S1",
            text="コードで認証資格情報を安全に使用することが望ましい。",
        ),
        AnalysisFragment(
            fragment_id="AF-0002",
            source_ref="S1",
            text="この制約は漏洩防止のためである。",
        ),
    ]
    raw_fragments = [
        RawFragment(
            fragment_id="F-0001",
            source_ref="S1",
            text=analysis_fragments[0].text,
            span=Span(start=0, end=24),
            document_profile_id="DP-1",
            base_profile_version="v1",
        ),
        RawFragment(
            fragment_id="F-0002",
            source_ref="S1",
            text=analysis_fragments[1].text,
            span=Span(start=25, end=41),
            document_profile_id="DP-1",
            base_profile_version="v1",
        ),
    ]
    analysis_fragments[0].raw_fragment_ids = ["F-0001"]
    analysis_fragments[1].raw_fragment_ids = ["F-0002"]
    rule = Rule(
        rule_id="R-001",
        source_ref="S1",
        source_text=analysis_fragments[0].text,
        fragment_id="AF-0001",
        ast=ShouldNode(op="SHOULD", actor="C_SYSTEM", action="C_USE", object="C_CREDENTIAL"),
    )

    nodes, summary, review_links = SpecKnowledgeIndexService().build(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        fragment_validation_reports=[],
        rules=[rule],
        links=[],
        fallback_queue=[],
        review_queue=[],
        concepts=[],
    )

    rationale_node = nodes[1]
    assert rationale_node.structure is not None
    assert rationale_node.structure["explains"] == ["SKN-0001"]
    assert rationale_node.needs_review is True
    assert "spec_knowledge_link_requires_review" in rationale_node.review_reasons
    assert rationale_node.links[0].status == "candidate"
    assert review_links[0].from_type == "spec_knowledge"
    assert review_links[0].to_type == "spec_knowledge"
    assert review_links[0].role == "explains"
    assert review_links[0].status == "candidate"
    assert summary.needs_review_nodes == 1


def test_spec_knowledge_index_marks_ambiguous_glossary_subject_for_review() -> None:
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-0001",
            source_ref="S1",
            text="資格情報とは、システム認証に使用する秘密情報を指す。",
        )
    ]
    raw_fragments = [
        RawFragment(
            fragment_id="F-0001",
            source_ref="S1",
            text=analysis_fragments[0].text,
            span=Span(start=0, end=28),
            document_profile_id="DP-1",
            base_profile_version="v1",
        )
    ]
    analysis_fragments[0].raw_fragment_ids = ["F-0001"]
    concepts = [
        Concept(
            concept_id="C_CREDENTIAL",
            type="entity",
            canonical_name="資格情報",
        ),
        Concept(
            concept_id="C_API_CREDENTIAL",
            type="entity",
            canonical_name="API資格情報",
            aliases=["資格情報"],
        ),
    ]

    nodes, summary, review_links = SpecKnowledgeIndexService().build(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        fragment_validation_reports=[],
        rules=[],
        links=[],
        fallback_queue=[],
        review_queue=[],
        concepts=concepts,
    )

    glossary_node = nodes[0]
    assert glossary_node.structure is not None
    assert glossary_node.structure["type"] == "definition"
    assert glossary_node.structure["term"] == "資格情報"
    assert glossary_node.structure["subject"] is None
    assert glossary_node.structure["subject_candidates"] == [
        {"concept_id": "C_API_CREDENTIAL", "reason": "alias_match", "confidence": 1.0},
        {"concept_id": "C_CREDENTIAL", "reason": "exact_match", "confidence": 1.0},
    ]
    assert glossary_node.concept_ids == ["C_API_CREDENTIAL", "C_CREDENTIAL"]
    assert glossary_node.needs_review is True
    assert "glossary_subject_ambiguous:資格情報" in glossary_node.review_reasons
    assert review_links == []
    assert summary.needs_review_nodes == 1


def test_spec_knowledge_index_emits_subject_candidates_for_partial_glossary_match() -> None:
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-0001",
            source_ref="S1",
            text="API認証資格情報とは、APIやシステム認証に使用する秘密情報を指す。",
        )
    ]
    raw_fragments = [
        RawFragment(
            fragment_id="F-0001",
            source_ref="S1",
            text=analysis_fragments[0].text,
            span=Span(start=0, end=35),
            document_profile_id="DP-1",
            base_profile_version="v1",
        )
    ]
    analysis_fragments[0].raw_fragment_ids = ["F-0001"]

    nodes, _, _ = SpecKnowledgeIndexService().build(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        fragment_validation_reports=[],
        rules=[],
        links=[],
        fallback_queue=[],
        review_queue=[],
        concepts=[
            Concept(
                concept_id="C_CREDENTIAL",
                type="entity",
                canonical_name="認証資格情報",
            )
        ],
    )

    glossary_node = nodes[0]
    assert glossary_node.structure is not None
    assert glossary_node.structure["subject"] is None
    assert glossary_node.structure["subject_candidates"] == [
        {
            "concept_id": "C_CREDENTIAL",
            "reason": "partial_alias_match",
            "confidence": 0.82,
        }
    ]
    assert glossary_node.concept_ids == ["C_CREDENTIAL"]
    assert glossary_node.needs_review is True
    assert glossary_node.review_reasons == ["glossary_subject_candidate_review:API認証資格情報"]


def test_spec_knowledge_index_emits_subject_candidates_for_contains_partial_match() -> None:
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-0001",
            source_ref="S1",
            text="資格情報とは、APIやシステム認証に使用する秘密情報を指す。",
        )
    ]
    raw_fragments = [
        RawFragment(
            fragment_id="F-0001",
            source_ref="S1",
            text=analysis_fragments[0].text,
            span=Span(start=0, end=31),
            document_profile_id="DP-1",
            base_profile_version="v1",
        )
    ]
    analysis_fragments[0].raw_fragment_ids = ["F-0001"]

    nodes, _, _ = SpecKnowledgeIndexService().build(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        fragment_validation_reports=[],
        rules=[],
        links=[],
        fallback_queue=[],
        review_queue=[],
        concepts=[
            Concept(
                concept_id="C_CREDENTIAL",
                type="entity",
                canonical_name="認証資格情報",
            )
        ],
    )

    glossary_node = nodes[0]
    assert glossary_node.structure is not None
    assert glossary_node.structure["subject"] is None
    assert glossary_node.structure["subject_candidates"] == [
        {
            "concept_id": "C_CREDENTIAL",
            "reason": "contains_alias_match",
            "confidence": 0.78,
        }
    ]
    assert glossary_node.concept_ids == ["C_CREDENTIAL"]
    assert glossary_node.needs_review is True
    assert glossary_node.review_reasons == ["glossary_subject_candidate_review:資格情報"]


def test_spec_knowledge_index_uses_engine_policy_for_classifier_defaults() -> None:
    service = SpecKnowledgeIndexService(
        spec_knowledge_policy=SpecKnowledgePolicy(
            glossary_patterns=[r"^(?P<term>[^:]+):(?P<description>.+)$"],
            rationale_keywords=["背景"],
            unresolved_keywords=["保留"],
            assumption_keywords=["前提"],
            constraint_keywords=["制約"],
            example_keywords=["例えば"],
            note_keywords=["なお"],
            default_classified_confidence=0.81,
            default_unknown_confidence=0.22,
            rationale_link_confidence=0.66,
            rationale_link_requires_adjacent_rule=False,
        )
    )

    glossary_nodes, _, _ = service.build(
        analysis_fragments=[
            AnalysisFragment(fragment_id="AF-0001", source_ref="S1", text="資格情報: 秘密情報")
        ],
        raw_fragments=[],
        fragment_validation_reports=[],
        rules=[],
        links=[],
        fallback_queue=[],
        review_queue=[],
        concepts=[
            Concept(concept_id="C_CREDENTIAL", type="entity", canonical_name="資格情報")
        ],
    )
    unresolved_nodes, _, _ = service.build(
        analysis_fragments=[
            AnalysisFragment(fragment_id="AF-0002", source_ref="S1", text="IAM の扱いは保留。")
        ],
        raw_fragments=[],
        fragment_validation_reports=[],
        rules=[],
        links=[],
        fallback_queue=[],
        review_queue=[],
        concepts=[],
    )

    assert glossary_nodes[0].kind == "glossary"
    assert glossary_nodes[0].confidence == 0.81
    assert glossary_nodes[0].structure is not None
    assert glossary_nodes[0].structure["subject"] == "C_CREDENTIAL"
    assert unresolved_nodes[0].kind == "unresolved"
    assert unresolved_nodes[0].confidence == 0.81


def test_spec_knowledge_index_classifies_additional_kinds() -> None:
    service = SpecKnowledgeIndexService(
        spec_knowledge_policy=SpecKnowledgePolicy(
            glossary_patterns=[],
            rationale_keywords=[],
            unresolved_keywords=[],
            assumption_keywords=["前提"],
            constraint_keywords=["制約"],
            example_keywords=["例えば"],
            note_keywords=["なお"],
        )
    )

    nodes, _, _ = service.build(
        analysis_fragments=[
            AnalysisFragment(
                fragment_id="AF-0001",
                source_ref="S1",
                text="前提: 管理者が設定済みであること。",
            ),
            AnalysisFragment(
                fragment_id="AF-0002",
                source_ref="S1",
                text="この制約は 100 件までとする。",
            ),
            AnalysisFragment(
                fragment_id="AF-0003",
                source_ref="S1",
                text="例えば、管理者は再承認できる。",
            ),
            AnalysisFragment(
                fragment_id="AF-0004",
                source_ref="S1",
                text="なお、この値は保存されない。",
            ),
        ],
        raw_fragments=[],
        fragment_validation_reports=[],
        rules=[],
        links=[],
        fallback_queue=[],
        review_queue=[],
        concepts=[],
    )

    assert [node.kind for node in nodes] == ["assumption", "constraint", "example", "note"]
    assert nodes[0].structure == {"type": "assumption", "assumption": nodes[0].source_text}
    assert nodes[1].structure == {"type": "constraint", "constraint": nodes[1].source_text}
    assert nodes[2].structure == {"type": "example", "example": nodes[2].source_text}
    assert nodes[3].structure == {"type": "note", "note": nodes[3].source_text}
