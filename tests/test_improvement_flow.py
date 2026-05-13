import json
import sys
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.ast import MayNode
from semantic_dsl_lab.models.ast_quality import (
    AstCoverageMatrix,
    AstCoverageSummary,
    AstQualityFinding,
    AstQualityReport,
    AstReviewSummary,
)
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.improvement import ImprovementReviewItem, ReviewDecision
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode
from semantic_dsl_lab.services.ast_metadata_service import AstMetadataService
from semantic_dsl_lab.services.fragment_identity_service import FragmentIdentityService
from semantic_dsl_lab.services.improvement_patch_apply_service import (
    ImprovementPatchApplyService,
)
from semantic_dsl_lab.services.improvement_patch_generator_service import (
    ImprovementPatchGeneratorService,
)
from semantic_dsl_lab.services.improvement_review_builder_service import (
    ImprovementReviewBuilderService,
)
from semantic_dsl_lab.services.rule_service import RuleService


def _report(findings: list[AstQualityFinding]) -> AstQualityReport:
    return AstQualityReport(
        coverage_summary=AstCoverageSummary(),
        coverage_matrix=AstCoverageMatrix(),
        gap_findings=findings,
        consistency_findings=[],
        unparsed_fragments=[],
        review_summary=AstReviewSummary(),
    )


def _write_registry(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "registry_id": "REG-1",
                "version": "v1",
                "concepts": [
                    {
                        "concept_id": "C_CREDENTIAL",
                        "canonical_name": "認証資格情報",
                        "type": "entity",
                        "aliases": [],
                        "status": "active",
                        "description": "",
                        "source_refs": [],
                        "created_from": [],
                        "updated_at": "2026-05-13",
                    }
                ],
                "relations": [],
                "merge_blocks": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _write_templates(path: Path) -> None:
    path.write_text(
        json.dumps(
            [
                {
                    "template_id": "T-001",
                    "name": "default template",
                    "patterns": [{"examples": ["既存パターン"]}],
                    "output_op": "SHALL",
                    "constraints": [],
                    "required_bindings": ["action"],
                    "optional_bindings": [],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _write_profile(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "profile_id": "DOC-001",
                "profile_type": "document",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {"add": [], "remove": []},
                    "protected_singleton_terms": {"add": [], "remove": []},
                    "contextual_protected_terms": {"add": [], "remove": []},
                    "context_terms": {"add": [], "remove": []},
                    "suppressed_terms": {"add": [], "remove": []},
                    "manual_terms": {"add": [], "remove": []},
                    "contextual_merge_blocklist": [],
                },
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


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
) -> Rule:
    ast = AstMetadataService.assign_metadata(
        MayNode(op="MAY", actor="C_USER", action="C_SHARE", object="C_CREDENTIAL"),
        fragment,
    )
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


def test_missing_glossary_review_and_patch_generation() -> None:
    findings = [
        AstQualityFinding(
            finding_id="AQS-001",
            finding_type="missing_glossary",
            severity="warning",
            target_concept_id="C_CREDENTIAL",
            message="missing glossary",
            related_ast_ids=["AST-1"],
            related_fragment_ids=["AF-1"],
            recommended_action="add glossary",
        )
    ]

    review_items = ImprovementReviewBuilderService().build(
        findings=findings,
        spec_knowledge_nodes=[],
    )

    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [
            ReviewDecision(
                review_id=review_items[0].review_id,
                decision="accept",
                action="add_glossary_node",
                glossary_description="認証に使う秘密情報",
            )
        ],
    )

    assert len(review_items) == 1
    assert review_items[0].recommended_actions == ["add_glossary_node", "suppress_finding"]
    assert patches[0].action == "add_glossary_node"
    assert patches[0].node_payload["subject"] == "C_CREDENTIAL"


def test_glossary_subject_candidate_review_generates_add_alias_patch() -> None:
    node = SpecKnowledgeNode(
        node_id="SKN-0001",
        fragment_id="AF-0001",
        source_text="資格情報とは、秘密情報を指す。",
        kind="glossary",
        status="needs_review",
        confidence=0.8,
        structure={
            "type": "definition",
            "term": "資格情報",
            "subject": None,
            "subject_candidates": [
                {
                    "concept_id": "C_CREDENTIAL",
                    "reason": "contains_alias_match",
                    "confidence": 0.78,
                }
            ],
            "description": "秘密情報",
        },
        concept_ids=["C_CREDENTIAL"],
        review_reasons=["glossary_subject_candidate_review:資格情報"],
        needs_review=True,
    )

    review_items = ImprovementReviewBuilderService().build(findings=[], spec_knowledge_nodes=[node])
    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [
            ReviewDecision(
                review_id=review_items[0].review_id,
                decision="accept",
                action="add_alias",
            )
        ],
    )

    assert review_items[0].source_term == "資格情報"
    assert patches[0].action == "add_alias"
    assert patches[0].alias == "資格情報"
    assert patches[0].target_concept_id == "C_CREDENTIAL"


def test_missing_rationale_suppress_patch_dry_run_does_not_modify_policy(tmp_path: Path) -> None:
    findings = [
        AstQualityFinding(
            finding_id="AQS-002",
            finding_type="missing_rationale",
            severity="info",
            target_concept_id="C_CREDENTIAL",
            message="missing rationale",
            related_ast_ids=["AST-2"],
            related_fragment_ids=["AF-2"],
            recommended_action="add rationale",
        )
    ]
    policy_path = tmp_path / "ast_quality_policy.json"
    policy_path.write_text('{"suppressions":[]}', encoding="utf-8")

    review_items = ImprovementReviewBuilderService().build(
        findings=findings,
        spec_knowledge_nodes=[],
    )
    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [ReviewDecision(review_id=review_items[0].review_id, decision="suppress")],
    )
    before = policy_path.read_text(encoding="utf-8")

    summary = ImprovementPatchApplyService().apply(
        patches=patches,
        ast_quality_policy_path=policy_path,
        write=False,
    )

    assert summary.dry_run is True
    assert policy_path.read_text(encoding="utf-8") == before


def test_contradiction_review_generates_convert_to_issue_patch() -> None:
    findings = [
        AstQualityFinding(
            finding_id="AQC-001",
            finding_type="contradiction",
            severity="error",
            message="contradiction",
            related_ast_ids=["AST-3"],
            related_fragment_ids=["AF-3"],
            recommended_action="review contradiction",
        )
    ]
    review_items = ImprovementReviewBuilderService().build(
        findings=findings,
        spec_knowledge_nodes=[],
    )
    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [ReviewDecision(review_id=review_items[0].review_id, decision="convert_to_issue")],
    )

    assert patches[0].action == "convert_to_issue"
    assert patches[0].target_type == "issue"


def test_apply_improvement_patches_updates_registry_and_policy_and_rerun_summary(
    tmp_path: Path,
) -> None:
    registry_path = tmp_path / "registry.json"
    policy_path = tmp_path / "ast_quality_policy.json"
    _write_registry(registry_path)
    policy_path.write_text('{"suppressions":[]}', encoding="utf-8")

    review_items = ImprovementReviewBuilderService().build(
        findings=[
            AstQualityFinding(
                finding_id="AQS-003",
                finding_type="missing_rationale",
                severity="info",
                target_concept_id="C_CREDENTIAL",
                message="missing rationale",
                related_ast_ids=["AST-4"],
                related_fragment_ids=["AF-4"],
                recommended_action="add rationale",
            )
        ],
        spec_knowledge_nodes=[
            SpecKnowledgeNode(
                node_id="SKN-0010",
                fragment_id="AF-0009",
                source_text="資格情報とは、秘密情報を指す。",
                kind="glossary",
                status="needs_review",
                confidence=0.7,
                structure={
                    "type": "definition",
                    "term": "資格情報",
                    "subject": None,
                    "subject_candidates": [],
                    "description": "秘密情報",
                },
                concept_ids=["C_CREDENTIAL"],
                review_reasons=["glossary_subject_candidate_review:資格情報"],
                needs_review=True,
            )
        ],
    )
    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [
            ReviewDecision(review_id=review_items[0].review_id, decision="suppress"),
            ReviewDecision(
                review_id=review_items[1].review_id,
                decision="accept",
                action="add_alias",
            ),
        ],
    )

    before_report = _report(
        [
            AstQualityFinding(
                finding_id="AQS-003",
                finding_type="missing_rationale",
                severity="info",
                target_concept_id="C_CREDENTIAL",
                message="missing rationale",
                related_ast_ids=["AST-4"],
                related_fragment_ids=["AF-4"],
                recommended_action="add rationale",
            )
        ]
    )
    after_report = _report([])

    summary = ImprovementPatchApplyService().apply(
        patches=patches,
        concept_registry_path=registry_path,
        ast_quality_policy_path=policy_path,
        write=True,
        before_report=before_report,
        after_report=after_report,
    )

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    policy = json.loads(policy_path.read_text(encoding="utf-8"))

    assert summary.dry_run is False
    assert summary.rerun_summary["finding_reduction"] == 1
    assert "資格情報" in registry["concepts"][0]["aliases"]
    assert policy["suppressions"][0]["finding_type"] == "missing_rationale"


def test_apply_improvement_patches_updates_template_and_profile(tmp_path: Path) -> None:
    templates_path = tmp_path / "templates.json"
    profile_path = tmp_path / "document_profile.json"
    _write_templates(templates_path)
    _write_profile(profile_path)

    review_items = [
        ImprovementReviewItem(
            review_id="IR-0200",
            source_type="finding",
            source_id="AQS-200",
            finding_type="missing_exception",
            target_type="template",
            title="template patch target",
            summary="template patch target",
            recommended_actions=["add_template_pattern"],
            related_ast_ids=["AST-200"],
            related_fragment_ids=["AF-200"],
        ),
        ImprovementReviewItem(
            review_id="IR-0201",
            source_type="finding",
            source_id="AQS-201",
            finding_type="term_inconsistency",
            target_type="profile",
            title="profile term target",
            summary="profile term target",
            recommended_actions=["update_profile_term"],
            related_ast_ids=["AST-201"],
            related_fragment_ids=["AF-201"],
        ),
    ]
    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [
            ReviewDecision(
                review_id=review_items[0].review_id,
                decision="accept",
                action="add_template_pattern",
                template_id="T-001",
                template_pattern="新しいテンプレート例",
            ),
            ReviewDecision(
                review_id=review_items[1].review_id,
                decision="accept",
                action="update_profile_term",
                profile_term_type="manual_terms",
                profile_term_value="IAM",
            ),
        ],
    )

    summary = ImprovementPatchApplyService().apply(
        patches=patches,
        templates_path=templates_path,
        document_profile_path=profile_path,
        write=True,
    )

    templates = json.loads(templates_path.read_text(encoding="utf-8"))
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert summary.dry_run is False
    assert "新しいテンプレート例" in templates[0]["patterns"][0]["examples"]
    assert "IAM" in profile["ai_candidate_review"]["manual_terms"]["add"]


def test_improvement_cli_round_trip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    report_path = tmp_path / "ast_quality_report.json"
    spec_knowledge_path = tmp_path / "spec_knowledge_nodes.json"
    review_dir = tmp_path / "review"
    patch_dir = tmp_path / "patches"
    registry_path = tmp_path / "registry.json"
    policy_path = tmp_path / "ast_quality_policy.json"
    decisions_path = tmp_path / "decisions.json"

    report_path.write_text(
        json.dumps(
            _report(
                [
                    AstQualityFinding(
                        finding_id="AQS-100",
                        finding_type="missing_rationale",
                        severity="info",
                        target_concept_id="C_CREDENTIAL",
                        message="missing rationale",
                        related_ast_ids=["AST-100"],
                        related_fragment_ids=["AF-100"],
                        recommended_action="add rationale",
                    )
                ]
            ).model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    spec_knowledge_path.write_text("[]", encoding="utf-8")
    _write_registry(registry_path)
    policy_path.write_text('{"suppressions":[]}', encoding="utf-8")

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "build-improvement-review",
            "--input-file",
            str(report_path),
            "--spec-knowledge-file",
            str(spec_knowledge_path),
            "--output-dir",
            str(review_dir),
        ],
    )
    main()

    review_items = json.loads(
        (review_dir / "improvement_review_items.json").read_text(encoding="utf-8")
    )
    decisions_path.write_text(
        json.dumps(
            [
                {
                    "review_id": review_items[0]["review_id"],
                    "decision": "suppress",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "generate-improvement-patches",
            "--review-input-file",
            str(review_dir / "improvement_review_items.json"),
            "--input-file",
            str(decisions_path),
            "--output-dir",
            str(patch_dir),
        ],
    )
    main()

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "apply-improvement-patches",
            "--patch-dir",
            str(patch_dir),
            "--quality-policy",
            str(policy_path),
            "--write",
        ],
    )
    main()

    captured = capsys.readouterr()
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    assert "Improvement apply result:" in captured.out
    assert policy["suppressions"][0]["finding_type"] == "missing_rationale"


def test_improvement_cli_validates_and_applies_template_and_profile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    patch_dir = tmp_path / "patches"
    templates_path = tmp_path / "templates.json"
    profile_path = tmp_path / "document_profile.json"
    patch_dir.mkdir()
    _write_templates(templates_path)
    _write_profile(profile_path)

    (patch_dir / "IMP-0001.json").write_text(
        json.dumps(
            {
                "patch_id": "IMP-0001",
                "target_type": "template",
                "action": "add_template_pattern",
                "review_id": "IR-0001",
                "source_id": "AQS-300",
                "template_id": "T-001",
                "template_pattern": "CLIテンプレート例",
                "reason": "add template",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (patch_dir / "IMP-0002.json").write_text(
        json.dumps(
            {
                "patch_id": "IMP-0002",
                "target_type": "profile",
                "action": "update_profile_term",
                "review_id": "IR-0002",
                "source_id": "AQS-301",
                "profile_term_type": "context_terms",
                "profile_term_value": "コード",
                "reason": "update profile",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "validate-improvement-patches",
            "--patch-dir",
            str(patch_dir),
            "--templates",
            str(templates_path),
            "--document-profile",
            str(profile_path),
        ],
    )
    main()

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "apply-improvement-patches",
            "--patch-dir",
            str(patch_dir),
            "--templates",
            str(templates_path),
            "--document-profile",
            str(profile_path),
            "--write",
        ],
    )
    main()

    templates = json.loads(templates_path.read_text(encoding="utf-8"))
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert "CLIテンプレート例" in templates[0]["patterns"][0]["examples"]
    assert "コード" in profile["ai_candidate_review"]["context_terms"]["add"]


def test_apply_improvement_patches_creates_issue_manifest(tmp_path: Path) -> None:
    review_items = ImprovementReviewBuilderService().build(
        findings=[
            AstQualityFinding(
                finding_id="AQC-900",
                finding_type="contradiction",
                severity="error",
                message="contradiction detected",
                related_ast_ids=["AST-900"],
                related_fragment_ids=["AF-900"],
                recommended_action="review contradiction",
            )
        ],
        spec_knowledge_nodes=[],
    )
    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [
            ReviewDecision(
                review_id=review_items[0].review_id,
                decision="convert_to_issue",
                note="要個別調査",
            )
        ],
    )
    issues_path = tmp_path / "issues.json"

    summary = ImprovementPatchApplyService().apply(
        patches=patches,
        issues_path=issues_path,
        write=True,
    )

    issues = json.loads(issues_path.read_text(encoding="utf-8"))
    assert summary.created_issue_ids == ["IMP-ISSUE-0001"]
    assert issues[0]["title"].startswith("contradiction:")
    assert "要個別調査" in issues[0]["body"]


def test_apply_improvement_patches_writes_history(tmp_path: Path) -> None:
    review_items = ImprovementReviewBuilderService().build(
        findings=[
            AstQualityFinding(
                finding_id="AQS-910",
                finding_type="missing_rationale",
                severity="info",
                target_concept_id="C_CREDENTIAL",
                message="missing rationale",
                related_ast_ids=["AST-910"],
                related_fragment_ids=["AF-910"],
                recommended_action="add rationale",
            )
        ],
        spec_knowledge_nodes=[],
    )
    patches = ImprovementPatchGeneratorService().generate(
        review_items,
        [ReviewDecision(review_id=review_items[0].review_id, decision="suppress")],
    )
    policy_path = tmp_path / "ast_quality_policy.json"
    history_path = tmp_path / "improvement_history.json"
    policy_path.write_text('{"suppressions":[]}', encoding="utf-8")

    summary = ImprovementPatchApplyService().apply(
        patches=patches,
        ast_quality_policy_path=policy_path,
        history_path=history_path,
        write=True,
    )

    history = json.loads(history_path.read_text(encoding="utf-8"))
    assert summary.applied_patch_ids == ["IMP-0001"]
    assert history[0]["patch_id"] == "IMP-0001"
    assert history[0]["outcome"] == "applied"


def test_improvement_cli_applies_convert_to_issue(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    patch_dir = tmp_path / "patches"
    issues_path = tmp_path / "issues.json"
    patch_dir.mkdir()
    (patch_dir / "IMP-0003.json").write_text(
        json.dumps(
            {
                "patch_id": "IMP-0003",
                "target_type": "issue",
                "action": "convert_to_issue",
                "review_id": "IR-0003",
                "source_id": "AQC-003",
                "finding_type": "contradiction",
                "issue_title": "contradiction: needs escalation",
                "issue_body": "source_id: AQC-003\n\n要確認",
                "reason": "convert to issue",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "validate-improvement-patches",
            "--patch-dir",
            str(patch_dir),
            "--issues-file",
            str(issues_path),
        ],
    )
    main()

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "apply-improvement-patches",
            "--patch-dir",
            str(patch_dir),
            "--issues-file",
            str(issues_path),
            "--write",
        ],
    )
    main()

    issues = json.loads(issues_path.read_text(encoding="utf-8"))
    assert issues[0]["issue_id"] == "IMP-ISSUE-0001"
    assert issues[0]["source_patch_id"] == "IMP-0003"


def test_improvement_cli_writes_history_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    patch_dir = tmp_path / "patches"
    policy_path = tmp_path / "ast_quality_policy.json"
    history_path = tmp_path / "improvement_history.json"
    patch_dir.mkdir()
    policy_path.write_text('{"suppressions":[]}', encoding="utf-8")
    (patch_dir / "IMP-0004.json").write_text(
        json.dumps(
            {
                "patch_id": "IMP-0004",
                "target_type": "quality_policy",
                "action": "suppress_finding",
                "review_id": "IR-0004",
                "source_id": "AQS-004",
                "finding_type": "missing_rationale",
                "target_concept_id": "C_CREDENTIAL",
                "reason": "history test",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "apply-improvement-patches",
            "--patch-dir",
            str(patch_dir),
            "--quality-policy",
            str(policy_path),
            "--history-file",
            str(history_path),
            "--write",
        ],
    )
    main()

    history = json.loads(history_path.read_text(encoding="utf-8"))
    assert history[0]["patch_id"] == "IMP-0004"
    assert history[0]["outcome"] == "applied"


def test_improvement_cli_auto_reruns_ast_quality_and_writes_readable_summary(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    patch_dir = tmp_path / "patches"
    policy_path = tmp_path / "ast_quality_policy.json"
    ast_path = tmp_path / "rules.json"
    fragments_path = tmp_path / "analysis_fragments.json"
    rerun_output_dir = tmp_path / "rerun"
    patch_dir.mkdir()
    fragment = _make_fragment("AF-0001", "ユーザーは資格情報を共有してよい。", 1)
    rule = _make_rule("R-001", fragment)
    policy_path.write_text('{"suppressions":[]}', encoding="utf-8")
    ast_path.write_text(
        json.dumps([rule.model_dump(mode="json")], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    fragments_path.write_text(
        json.dumps([fragment.model_dump(mode="json")], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (patch_dir / "IMP-0005.json").write_text(
        json.dumps(
            {
                "patch_id": "IMP-0005",
                "target_type": "quality_policy",
                "action": "suppress_finding",
                "review_id": "IR-0005",
                "source_id": "AQS-005",
                "finding_type": "missing_error_case",
                "target_concept_id": "C_CREDENTIAL",
                "reason": "auto rerun test",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "apply-improvement-patches",
            "--patch-dir",
            str(patch_dir),
            "--quality-policy",
            str(policy_path),
            "--ast-file",
            str(ast_path),
            "--fragments-file",
            str(fragments_path),
            "--output-dir",
            str(rerun_output_dir),
            "--write",
        ],
    )
    main()

    captured = capsys.readouterr()
    rerun_report = json.loads(
        (rerun_output_dir / "ast_quality_report.json").read_text(encoding="utf-8")
    )
    assert "applied_action_counts: suppress_finding=1" in captured.out
    assert "rerun_output_dir:" in captured.out
    assert "finding_reduction: 1" in captured.out
    assert all(
        item["finding_type"] != "missing_error_case" for item in rerun_report["gap_findings"]
    )
