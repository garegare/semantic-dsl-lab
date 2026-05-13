import json
import sys
from pathlib import Path
from typing import cast

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.ast import AstModifier, AstNode, MayNode, MustNotNode
from semantic_dsl_lab.models.concept_registry import ConceptRegistry, RegistryConcept
from semantic_dsl_lab.models.engine_policy import (
    AstQualityPolicy,
    AstQualitySuppression,
    SpecKnowledgePolicy,
)
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.profile import (
    EffectiveAICandidateReviewProfileSettings,
    EffectiveProfile,
)
from semantic_dsl_lab.models.review import QueueItem
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode
from semantic_dsl_lab.services.ast_metadata_service import AstMetadataService
from semantic_dsl_lab.services.ast_quality_analyzer import AstQualityAnalyzer
from semantic_dsl_lab.services.fragment_identity_service import FragmentIdentityService
from semantic_dsl_lab.services.rule_service import RuleService


def _make_fragment(fragment_id: str, text: str, sequence: int) -> AnalysisFragment:
    identity = FragmentIdentityService()
    fragment = AnalysisFragment(
        fragment_id=fragment_id,
        source_ref="DOC-1",
        text=text,
        sequence=sequence,
        raw_fragment_ids=[],
        source_block_ids=[],
        heading_path=[],
        content_key=identity.build_content_key(text),
        location_key=identity.build_location_key([], sequence),
        source_fingerprint=identity.build_source_fingerprint(text),
    )
    fragment.fragment_key = identity.build_fragment_key(
        fragment.fragment_kind,
        fragment.content_key,
    )
    return fragment


def _make_rule(
    rule_id: str,
    fragment: AnalysisFragment,
    ast: AstNode,
) -> Rule:
    ast = AstMetadataService.assign_metadata(ast, fragment)
    rule = RuleService().create(
        rule_id=rule_id,
        source_ref=fragment.source_ref,
        source_text=fragment.text,
        fragment_id=fragment.fragment_id,
        ast=ast,
        confidence=0.95,
        unresolved=[],
    )
    rule.ast_id = ast.ast_id
    rule.ast_key = ast.ast_key
    return rule


def _make_registry() -> ConceptRegistry:
    return ConceptRegistry(
        registry_id="REG-1",
        version="v1",
        concepts=[
            RegistryConcept(
                concept_id=concept_id,
                canonical_name=concept_id,
                type="entity",
                updated_at="2026-05-10",
            )
            for concept_id in [
                "C_USER",
                "C_ADMIN",
                "C_SHARE",
                "C_CREDENTIAL",
            ]
        ],
    )


def _make_profile(
    *,
    context_terms: list[str] | None = None,
    suppressed_terms: list[str] | None = None,
) -> EffectiveProfile:
    return EffectiveProfile(
        profile_id="P-1",
        profile_type="document",
        ai_candidate_review=EffectiveAICandidateReviewProfileSettings(
            context_terms=context_terms or [],
            suppressed_terms=suppressed_terms or [],
        ),
    )


def test_ast_quality_analyzer_reports_coverage_contradiction_and_unparsed() -> None:
    fragment1 = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    fragment2 = _make_fragment("AF-0002", "ユーザーは資格情報を共有してはいけない。", 2)
    fragment3 = _make_fragment("AF-0003", "管理者は資格情報を共有してよい。", 3)
    fragment4 = _make_fragment("AF-0004", "資格情報は安全な場所で保管すること。", 4)
    fragment5 = _make_fragment("AF-0005", "未知の概念を共有してはいけない。", 5)

    may_rule = _make_rule(
        "R-001",
        fragment1,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    must_not_rule = _make_rule(
        "R-002",
        fragment2,
        MustNotNode(op="MUST_NOT", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    admin_rule = _make_rule(
        "R-003",
        fragment3,
        MayNode(op="MAY", actor="C_ADMIN", action="C_SHARE", object="C_CREDENTIAL"),
    )
    unresolved_rule = _make_rule(
        "R-004",
        fragment5,
        MustNotNode(op="MUST_NOT", actor="C_USER", action="C_SHARE", object="C_UNKNOWN_SECRET"),
    )
    fallback_queue = [
        QueueItem(
            queue_id="FQ-001",
            queue_type="fallback",
            analysis_fragment_id=fragment4.fragment_id,
            source_text=fragment4.text,
            reasons=["no_template_match", "ast_build_failed"],
            status="needs_attention",
        )
    ]

    report = AstQualityAnalyzer().analyze(
        rules=[may_rule, must_not_rule, admin_rule, unresolved_rule],
        analysis_fragments=[fragment1, fragment2, fragment3, fragment4, fragment5],
        fallback_queue=fallback_queue,
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    assert report.coverage_summary.fragments_total == 5
    assert report.coverage_summary.fragments_with_ast == 4
    assert report.coverage_summary.fragments_without_ast == 1
    assert report.coverage_summary.template_match_failure_reasons["no_template_match"] == 1
    assert any(item.finding_type == "contradiction" for item in report.consistency_findings)
    assert any(item.finding_type == "unresolved_concept" for item in report.gap_findings)
    assert report.unparsed_fragments[0].fragment_id == "AF-0004"
    assert report.review_summary.manual_items == 1


def test_analyze_ast_quality_cli_writes_expected_reports(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    fragment1 = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    fragment2 = _make_fragment("AF-0002", "資格情報は安全な場所で保管すること。", 2)
    rule = _make_rule(
        "R-001",
        fragment1,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    ast_path = tmp_path / "rules.json"
    fragments_path = tmp_path / "analysis_fragments.json"
    fallback_path = tmp_path / "fallback_queue.json"
    registry_path = tmp_path / "registry.json"
    output_dir = tmp_path / "quality"

    ast_path.write_text(
        json.dumps([rule.model_dump(mode="json")], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    fragments_path.write_text(
        json.dumps(
            [fragment1.model_dump(mode="json"), fragment2.model_dump(mode="json")],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    fallback_path.write_text(
        json.dumps(
            [
                QueueItem(
                    queue_id="FQ-001",
                    queue_type="fallback",
                    analysis_fragment_id=fragment2.fragment_id,
                    source_text=fragment2.text,
                    reasons=["no_template_match", "ast_build_failed"],
                    status="needs_attention",
                ).model_dump(mode="json")
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    registry_path.write_text(
        json.dumps(_make_registry().model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "analyze-ast-quality",
            "--ast-file",
            str(ast_path),
            "--fragments-file",
            str(fragments_path),
            "--fallback-queue-file",
            str(fallback_path),
            "--concept-registry",
            str(registry_path),
            "--output-dir",
            str(output_dir),
        ],
    )
    main()

    coverage = json.loads((output_dir / "ast_coverage_summary.json").read_text(encoding="utf-8"))
    review_summary = json.loads(
        (output_dir / "ast_review_summary.json").read_text(encoding="utf-8")
    )
    unparsed = json.loads((output_dir / "ast_unparsed_fragments.json").read_text(encoding="utf-8"))

    assert coverage["fragments_total"] == 2
    assert coverage["fragments_without_ast"] == 1
    assert review_summary["manual_items"] == 1
    assert unparsed[0]["reason"] == "no_template_match"


def test_ast_quality_analyzer_detects_profile_term_conflict_by_surface() -> None:
    fragment = _make_fragment("AF-0001", "トークンを共有してはいけない。", 1)
    rule = _make_rule(
        "R-001",
        fragment,
        MustNotNode(op="MUST_NOT", actor="C_USER", action="C_SHARE", object="C_TOKEN"),
    )
    registry = ConceptRegistry(
        registry_id="REG-2",
        version="v1",
        concepts=[
            RegistryConcept(
                concept_id="C_USER",
                canonical_name="user",
                type="entity",
                updated_at="2026-05-10",
            ),
            RegistryConcept(
                concept_id="C_SHARE",
                canonical_name="share",
                type="action",
                updated_at="2026-05-10",
            ),
            RegistryConcept(
                concept_id="C_TOKEN",
                canonical_name="token",
                aliases=["access token"],
                type="entity",
                updated_at="2026-05-10",
            ),
        ],
    )

    report = AstQualityAnalyzer().analyze(
        rules=[rule],
        analysis_fragments=[fragment],
        fallback_queue=[],
        review_queue=[],
        concept_registry=registry,
        effective_profile=_make_profile(context_terms=["token"]),
    )

    assert any(item.finding_type == "term_inconsistency" for item in report.gap_findings)


def test_ast_quality_analyzer_uses_review_queue_reason_for_unparsed_fragment() -> None:
    fragment = _make_fragment("AF-0001", "人手確認が必要な断片です。", 1)

    report = AstQualityAnalyzer().analyze(
        rules=[],
        analysis_fragments=[fragment],
        fallback_queue=[],
        review_queue=[
            QueueItem(
                queue_id="RQ-001",
                queue_type="review",
                analysis_fragment_id=fragment.fragment_id,
                source_text=fragment.text,
                reasons=["needs_human_review"],
                status="ready",
            )
        ],
        concept_registry=None,
        effective_profile=None,
    )

    assert report.unparsed_fragments[0].reason == "needs_human_review"
    assert report.unparsed_fragments[0].suggested_next_action == "manual_review"


def test_ast_quality_analyzer_uses_spec_knowledge_nodes_for_gap_diagnosis() -> None:
    fragment1 = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    fragment2 = _make_fragment("AF-0002", "IAM の扱いは要確認。", 2)
    fragment3 = _make_fragment("AF-0003", "この制約は監査要件のためである。", 3)
    rule = _make_rule(
        "R-001",
        fragment1,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    rule_node = SpecKnowledgeNode(
        node_id="SKN-0001",
        fragment_id=fragment1.fragment_id,
        source_text=fragment1.text,
        kind="rule",
        structure={"type": "ast", "rule_id": rule.rule_id, "ast_id": rule.ast_id},
        concept_ids=["C_USER", "C_SHARE", "C_CREDENTIAL"],
    )
    unresolved_node = SpecKnowledgeNode(
        node_id="SKN-0002",
        fragment_id=fragment2.fragment_id,
        source_text=fragment2.text,
        kind="unresolved",
        structure={"type": "question", "question": fragment2.text},
        needs_review=True,
        review_reasons=["unresolved_fragment"],
    )
    rationale_node = SpecKnowledgeNode(
        node_id="SKN-0003",
        fragment_id=fragment3.fragment_id,
        source_text=fragment3.text,
        kind="rationale",
        structure={"type": "rationale", "explains": []},
        links=[],
    )

    report = AstQualityAnalyzer(
        spec_knowledge_policy=SpecKnowledgePolicy(
            rationale_diagnostics_enabled=True,
            rationale_diagnostics_scope="rule",
        )
    ).analyze(
        rules=[rule],
        analysis_fragments=[fragment1, fragment2, fragment3],
        spec_knowledge_nodes=[rule_node, unresolved_node, rationale_node],
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    finding_types = {item.finding_type for item in report.gap_findings}
    assert "missing_rationale" in finding_types
    assert "unresolved_spec_knowledge" in finding_types
    assert "background_without_rule" in finding_types
    assert "missing_glossary" not in finding_types
    assert report.coverage_summary.spec_knowledge_nodes_total == 3
    assert report.coverage_summary.spec_knowledge_rule_nodes == 1
    assert report.coverage_summary.spec_knowledge_rationale_nodes == 1
    assert report.coverage_summary.spec_knowledge_unresolved_nodes == 1


def test_ast_quality_analyzer_does_not_treat_spec_knowledge_only_fragment_as_unparsed() -> None:
    fragment = _make_fragment("AF-0001", "資格情報とは、秘密情報を指す。", 1)
    glossary_node = SpecKnowledgeNode(
        node_id="SKN-0001",
        fragment_id=fragment.fragment_id,
        source_text=fragment.text,
        kind="glossary",
        structure={
            "type": "definition",
            "term": "資格情報",
            "subject": "C_CREDENTIAL",
            "subject_candidates": [],
            "description": "秘密情報",
        },
        concept_ids=["C_CREDENTIAL"],
    )

    report = AstQualityAnalyzer().analyze(
        rules=[],
        analysis_fragments=[fragment],
        spec_knowledge_nodes=[glossary_node],
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    assert report.unparsed_fragments == []


def test_ast_quality_analyzer_ignores_ambiguous_glossary_for_missing_glossary_resolution() -> None:
    fragment = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    rule = _make_rule(
        "R-001",
        fragment,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    ambiguous_glossary = SpecKnowledgeNode(
        node_id="SKN-0001",
        fragment_id="AF-0002",
        source_text="資格情報とは、秘密情報を指す。",
        kind="glossary",
        structure={
            "type": "definition",
            "term": "資格情報",
            "subject": None,
            "subject_candidates": [
                {
                    "concept_id": "C_CREDENTIAL",
                    "reason": "partial_alias_match",
                    "confidence": 0.82,
                }
            ],
            "description": "秘密情報",
        },
        concept_ids=["C_CREDENTIAL", "C_API_CREDENTIAL"],
        needs_review=True,
    )

    report = AstQualityAnalyzer().analyze(
        rules=[rule],
        analysis_fragments=[fragment],
        spec_knowledge_nodes=[ambiguous_glossary],
        fallback_queue=[],
        review_queue=[],
        concept_registry=None,
        effective_profile=None,
    )

    missing_glossary = [
        item for item in report.gap_findings if item.finding_type == "missing_glossary"
    ]
    assert missing_glossary
    assert "C_CREDENTIAL" in missing_glossary[0].message


def test_ast_quality_analyzer_skips_missing_rationale_when_disabled() -> None:
    fragment = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    rule = _make_rule(
        "R-001",
        fragment,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    rule_node = SpecKnowledgeNode(
        node_id="SKN-0001",
        fragment_id=fragment.fragment_id,
        source_text=fragment.text,
        kind="rule",
        structure={"type": "ast", "rule_id": rule.rule_id, "ast_id": rule.ast_id},
    )

    report = AstQualityAnalyzer(
        spec_knowledge_policy=SpecKnowledgePolicy(rationale_diagnostics_enabled=False)
    ).analyze(
        rules=[rule],
        analysis_fragments=[fragment],
        spec_knowledge_nodes=[rule_node],
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    assert all(item.finding_type != "missing_rationale" for item in report.gap_findings)


def test_ast_quality_analyzer_groups_missing_rationale_by_target() -> None:
    fragment1 = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    fragment2 = _make_fragment("AF-0002", "管理者は資格情報を共有してよい。", 2)
    rule1 = _make_rule(
        "R-001",
        fragment1,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    rule2 = _make_rule(
        "R-002",
        fragment2,
        MayNode(op="MAY", actor="C_ADMIN", action="C_SHARE", object="C_CREDENTIAL"),
    )
    nodes = [
        SpecKnowledgeNode(
            node_id="SKN-0001",
            fragment_id=fragment1.fragment_id,
            source_text=fragment1.text,
            kind="rule",
            structure={"type": "ast", "rule_id": rule1.rule_id, "ast_id": rule1.ast_id},
        ),
        SpecKnowledgeNode(
            node_id="SKN-0002",
            fragment_id=fragment2.fragment_id,
            source_text=fragment2.text,
            kind="rule",
            structure={"type": "ast", "rule_id": rule2.rule_id, "ast_id": rule2.ast_id},
        ),
    ]

    report = AstQualityAnalyzer(
        spec_knowledge_policy=SpecKnowledgePolicy(
            rationale_diagnostics_enabled=True,
            rationale_diagnostics_scope="target_group",
            rationale_required_for_concepts=["C_CREDENTIAL"],
        )
    ).analyze(
        rules=[rule1, rule2],
        analysis_fragments=[fragment1, fragment2],
        spec_knowledge_nodes=nodes,
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    findings = [item for item in report.gap_findings if item.finding_type == "missing_rationale"]
    assert len(findings) == 1
    assert findings[0].target_concept_id == "C_CREDENTIAL"
    assert findings[0].related_fragment_ids == ["AF-0001", "AF-0002"]


def test_ast_quality_analyzer_filters_missing_rationale_to_security_sensitive_targets() -> None:
    fragment1 = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    fragment2 = _make_fragment("AF-0002", "ユーザーは監査ログを共有してよい。", 2)
    rule1 = _make_rule(
        "R-001",
        fragment1,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    rule2 = _make_rule(
        "R-002",
        fragment2,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_AUDIT_LOG"),
    )
    nodes = [
        SpecKnowledgeNode(
            node_id="SKN-0001",
            fragment_id=fragment1.fragment_id,
            source_text=fragment1.text,
            kind="rule",
            structure={"type": "ast", "rule_id": rule1.rule_id, "ast_id": rule1.ast_id},
        ),
        SpecKnowledgeNode(
            node_id="SKN-0002",
            fragment_id=fragment2.fragment_id,
            source_text=fragment2.text,
            kind="rule",
            structure={"type": "ast", "rule_id": rule2.rule_id, "ast_id": rule2.ast_id},
        ),
    ]

    report = AstQualityAnalyzer(
        spec_knowledge_policy=SpecKnowledgePolicy(
            rationale_diagnostics_enabled=True,
            rationale_diagnostics_scope="rule",
            rationale_required_for_security_sensitive_targets=True,
        )
    ).analyze(
        rules=[rule1, rule2],
        analysis_fragments=[fragment1, fragment2],
        spec_knowledge_nodes=nodes,
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    findings = [item for item in report.gap_findings if item.finding_type == "missing_rationale"]
    assert len(findings) == 1
    assert findings[0].related_fragment_ids == ["AF-0001"]


def test_ast_quality_analyzer_requires_rationale_for_modifier_concept_match() -> None:
    fragment = _make_fragment("AF-0001", "ユーザーは資格情報を安全に共有してよい。", 1)
    rule = _make_rule(
        "R-001",
        fragment,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_DOCUMENT"),
    )
    cast(MayNode, rule.ast).modifiers = [
        AstModifier(kind="manner", value="C_CREDENTIAL", source_text="資格情報を使って")
    ]
    rule_node = SpecKnowledgeNode(
        node_id="SKN-0001",
        fragment_id=fragment.fragment_id,
        source_text=fragment.text,
        kind="rule",
        structure={"type": "ast", "rule_id": rule.rule_id, "ast_id": rule.ast_id},
    )

    report = AstQualityAnalyzer(
        spec_knowledge_policy=SpecKnowledgePolicy(
            rationale_diagnostics_enabled=True,
            rationale_diagnostics_scope="rule",
            rationale_required_for_concepts=["C_CREDENTIAL"],
        )
    ).analyze(
        rules=[rule],
        analysis_fragments=[fragment],
        spec_knowledge_nodes=[rule_node],
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    findings = [item for item in report.gap_findings if item.finding_type == "missing_rationale"]
    assert len(findings) == 1
    assert findings[0].related_fragment_ids == ["AF-0001"]


def test_ast_quality_analyzer_applies_quality_policy_suppression() -> None:
    fragment = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    rule = _make_rule(
        "R-001",
        fragment,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )
    rule_node = SpecKnowledgeNode(
        node_id="SKN-0001",
        fragment_id=fragment.fragment_id,
        source_text=fragment.text,
        kind="rule",
        structure={"type": "ast", "rule_id": rule.rule_id, "ast_id": rule.ast_id},
    )

    report = AstQualityAnalyzer(
        spec_knowledge_policy=SpecKnowledgePolicy(
            rationale_diagnostics_enabled=True,
            rationale_diagnostics_scope="rule",
        ),
        ast_quality_policy=AstQualityPolicy(
            suppressions=[
                AstQualitySuppression(
                    finding_type="missing_rationale",
                    target_concept_id="C_CREDENTIAL",
                    reason="documented_exception",
                )
            ]
        ),
    ).analyze(
        rules=[rule],
        analysis_fragments=[fragment],
        spec_knowledge_nodes=[rule_node],
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    assert all(item.finding_type != "missing_rationale" for item in report.gap_findings)


def test_ast_quality_analyzer_uses_registry_as_glossary_source() -> None:
    fragment = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    rule = _make_rule(
        "R-001",
        fragment,
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
    )

    report = AstQualityAnalyzer().analyze(
        rules=[rule],
        analysis_fragments=[fragment],
        spec_knowledge_nodes=[],
        fallback_queue=[],
        review_queue=[],
        concept_registry=_make_registry(),
        effective_profile=None,
    )

    assert all(
        item.finding_type != "missing_glossary" for item in report.gap_findings
    )
