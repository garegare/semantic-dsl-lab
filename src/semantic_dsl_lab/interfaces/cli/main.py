import argparse
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.interfaces.cli.ai_candidate_review_commands import (
    compile_split_suggestions_command,
    run_ai_candidate_review_command,
)
from semantic_dsl_lab.interfaces.cli.analysis_session_commands import (
    run_analysis_session_command,
)
from semantic_dsl_lab.interfaces.cli.profile_commands import (
    bootstrap_profile_command,
    promote_profile_terms_command,
    validate_profiles_command,
)
from semantic_dsl_lab.models.ast import AstNode
from semantic_dsl_lab.models.ast_quality import AstQualityReport
from semantic_dsl_lab.models.bootstrap import (
    AICandidateManualReviewItem,
    AICandidateReviewInput,
    AICandidateReviewSkippedItem,
    AICandidateSuggestionBatch,
    ApplyResult,
    BootstrapReviewItem,
    CandidateSimilarity,
    CandidateSimilarityGroup,
    ConceptCandidate,
    DraftEvaluationResult,
)
from semantic_dsl_lab.models.concept_registry import ResolvedConcept
from semantic_dsl_lab.models.external_document import ExternalDocumentPayload
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.improvement import (
    ImprovementPatch,
    ImprovementReviewItem,
    ReviewDecision,
)
from semantic_dsl_lab.models.profile import EffectiveProfile
from semantic_dsl_lab.models.registry_patch import RegistryPatch
from semantic_dsl_lab.models.review import QueueItem
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode
from semantic_dsl_lab.pipeline.document_diff_pipeline import DocumentDiffPipeline
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline, ExtractionResult
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline
from semantic_dsl_lab.repositories.concept_registry_repository import (
    ConceptRegistryRepository,
)
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.ai_candidate_review_input_builder import (
    AICandidateReviewInputBuilder,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_validator import (
    AICandidateSuggestionValidator,
)
from semantic_dsl_lab.services.approved_resource_apply_service import (
    ApprovedResourceApplyService,
)
from semantic_dsl_lab.services.ast_quality_analyzer import AstQualityAnalyzer
from semantic_dsl_lab.services.bootstrap_draft_compiler import BootstrapDraftCompiler
from semantic_dsl_lab.services.concept_registry_resolver import ConceptRegistryResolver
from semantic_dsl_lab.services.concept_registry_service import ConceptRegistryService
from semantic_dsl_lab.services.draft_evaluation_service import DraftEvaluationService
from semantic_dsl_lab.services.effective_profile_service import EffectiveProfileService
from semantic_dsl_lab.services.external_document_adapter import ExternalDocumentAdapter
from semantic_dsl_lab.services.improvement_patch_apply_service import (
    ImprovementPatchApplyService,
)
from semantic_dsl_lab.services.improvement_patch_generator_service import (
    ImprovementPatchGeneratorService,
)
from semantic_dsl_lab.services.improvement_review_builder_service import (
    ImprovementReviewBuilderService,
)
from semantic_dsl_lab.services.registry_patch_generator_service import (
    RegistryPatchGeneratorService,
)


def _load_source_text(value: str) -> tuple[str, str]:
    path = Path(value)
    if value and path.exists() and path.is_file():
        return str(path), path.read_text(encoding="utf-8")
    return "CLI", value


def _include_statuses(include_candidates: bool) -> list[str]:
    return ["approved", "candidate"] if include_candidates else ["approved"]


def _print_evaluation_result(result: DraftEvaluationResult) -> None:
    print("Evaluation result:")
    print("before:")
    print(f"- rules: {result.before_rules}")
    print(f"- fallback_queue: {result.before_fallback_queue}")
    print(f"- review_queue: {result.before_review_queue}")
    print("after:")
    print(f"- rules: {result.after_rules}")
    print(f"- fallback_queue: {result.after_fallback_queue}")
    print(f"- review_queue: {result.after_review_queue}")
    if result.notes:
        print("notes:")
        for note in result.notes:
            print(f"- {note}")


def _print_apply_result(result: ApplyResult) -> None:
    print("Apply approved result:")
    print(f"- dry_run: {result.dry_run}")
    print(f"- applied_concepts: {len(result.applied_concepts)}")
    print(f"- applied_results: {len(result.applied_results)}")
    print(f"- applied_templates: {len(result.applied_templates)}")
    print(f"- applied_profile_rules: {len(result.applied_profile_rules)}")
    print(f"- applied_profile_term_settings: {len(result.applied_profile_term_settings)}")
    print(f"- skipped: {len(result.skipped)}")
    print(f"- conflicts: {len(result.conflicts)}")
    print(f"- warnings: {len(result.warnings)}")
    for label, values in (
        ("applied concept ids", result.applied_concepts),
        ("applied result ids", result.applied_results),
        ("applied template ids", result.applied_templates),
        ("applied profile rule ids", result.applied_profile_rules),
        ("applied profile term settings", result.applied_profile_term_settings),
        ("skipped details", result.skipped),
        ("conflicts", result.conflicts),
        ("warnings", result.warnings),
    ):
        if not values:
            continue
        print(f"- {label}:")
        for value in values:
            print(f"  - {value}")


def _resolve_resource_root(root: str | None) -> Path:
    return Path(root) if root else RESOURCES_DIR


def _resource_file(root: Path, *relative: str) -> Path:
    return root.joinpath(*relative)


def _print_document_diff_summary(summary: dict[str, int]) -> None:
    print("Document diff result:")
    print(f"- fragments unchanged: {summary.get('fragments_unchanged', 0)}")
    print(f"- fragments moved: {summary.get('fragments_moved', 0)}")
    print(f"- fragments heading_changed: {summary.get('fragments_heading_changed', 0)}")
    print(f"- fragments text_changed: {summary.get('fragments_text_changed', 0)}")
    print(f"- fragments added: {summary.get('fragments_added', 0)}")
    print(f"- fragments removed: {summary.get('fragments_removed', 0)}")
    print(f"- ast unchanged: {summary.get('ast_unchanged', 0)}")
    print(f"- ast modified: {summary.get('ast_modified', 0)}")
    print(f"- ast added: {summary.get('ast_added', 0)}")
    print(f"- ast removed: {summary.get('ast_removed', 0)}")


def _print_external_adapter_summary(summary: Mapping[str, object]) -> None:
    print("External adapter result:")
    print(f"- source_ref: {summary.get('source_ref')}")
    print(f"- segments: {summary.get('segment_count', 0)}")
    print(f"- document_blocks: {summary.get('document_block_count', 0)}")
    print(f"- raw_fragments: {summary.get('raw_fragment_count', 0)}")
    print(f"- analysis_fragments: {summary.get('analysis_fragment_count', 0)}")
    print(f"- diagnostics: {summary.get('diagnostic_count', 0)}")


def _load_model_list[T: BaseModel](path: Path, model_class: type[T]) -> list[T]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [model_class.model_validate(item) for item in data]


def _load_ast_quality_rules(path: Path) -> list[Rule]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise SystemExit("--ast-file must contain a JSON list")
    if not data:
        return []
    if isinstance(data[0], dict) and "ast" in data[0]:
        return [Rule.model_validate(item) for item in data]
    ast_adapter: TypeAdapter[AstNode] = TypeAdapter(AstNode)
    ast_nodes = [ast_adapter.validate_python(item) for item in data]
    return [
        Rule(
            rule_id=f"AST-{index:03d}",
            source_ref=ast.provenance.source_fragment_id or "AST",
            source_text="",
            fragment_id=ast.provenance.source_fragment_id,
            fragment_key=ast.provenance.source_fragment_key,
            source_fingerprint=ast.provenance.source_fingerprint,
            ast_id=ast.ast_id,
            ast_key=ast.ast_key,
            ast=ast,
            confidence=1.0,
            status="draft",
        )
        for index, ast in enumerate(ast_nodes, start=1)
    ]


def _write_ast_quality_outputs(output_dir: Path, report: AstQualityReport) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "ast_quality_report.json": report.model_dump(mode="json"),
        "ast_coverage_summary.json": report.coverage_summary.model_dump(mode="json"),
        "ast_coverage_matrix.json": report.coverage_matrix.model_dump(mode="json"),
        "ast_gap_findings.json": [item.model_dump(mode="json") for item in report.gap_findings],
        "ast_consistency_findings.json": [
            item.model_dump(mode="json") for item in report.consistency_findings
        ],
        "ast_unparsed_fragments.json": [
            item.model_dump(mode="json") for item in report.unparsed_fragments
        ],
        "ast_review_summary.json": report.review_summary.model_dump(mode="json"),
    }
    for filename, payload in outputs.items():
        (output_dir / filename).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _write_extraction_outputs(output_dir: Path, result: ExtractionResult) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "extraction_result.json": result.model_dump(mode="json"),
        "spec_knowledge_nodes.json": [
            item.model_dump(mode="json") for item in result.spec_knowledge_nodes
        ],
        "spec_knowledge_summary.json": result.spec_knowledge_summary.model_dump(mode="json"),
    }
    for filename, payload in outputs.items():
        (output_dir / filename).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _print_ast_quality_summary(report: AstQualityReport) -> None:
    print("AST quality result:")
    print(f"- fragments_total: {report.coverage_summary.fragments_total}")
    print(f"- fragments_with_ast: {report.coverage_summary.fragments_with_ast}")
    print(f"- fragments_without_ast: {report.coverage_summary.fragments_without_ast}")
    print(f"- ast_coverage_rate: {report.coverage_summary.ast_coverage_rate:.2f}")
    print(f"- gap_findings: {len(report.gap_findings)}")
    print(f"- consistency_findings: {len(report.consistency_findings)}")
    print(f"- unparsed_fragments: {len(report.unparsed_fragments)}")


def _load_bootstrap_review_inputs(bootstrap_output_dir: Path) -> tuple[
    list[ConceptCandidate],
    list[BootstrapReviewItem],
    list[CandidateSimilarity],
    list[CandidateSimilarityGroup],
]:
    return (
        _load_model_list(bootstrap_output_dir / "concept_candidates.json", ConceptCandidate),
        _load_model_list(bootstrap_output_dir / "bootstrap_review_items.json", BootstrapReviewItem),
        _load_model_list(bootstrap_output_dir / "candidate_similarities.json", CandidateSimilarity),
        _load_model_list(
            bootstrap_output_dir / "candidate_similarity_groups.json",
            CandidateSimilarityGroup,
        ),
    )


def _print_ai_review_input_summary(summary: Mapping[str, object]) -> None:
    print("AI review input result:")
    print(f"- llm_inputs: {summary.get('llm_inputs', 0)}")
    print(f"- singleton_candidate_items: {summary.get('singleton_candidate_items', 0)}")
    print(f"- manual_review_items: {summary.get('manual_review_items', 0)}")
    print(f"- skipped_items: {summary.get('skipped_items', 0)}")
    print(f"- unique_skipped_candidates: {summary.get('unique_skipped_candidates', 0)}")
    print(f"- llm_candidates_included: {summary.get('llm_candidates_included', 0)}")
    print(f"- manual_candidates_included: {summary.get('manual_candidates_included', 0)}")
    print(f"- similarity_groups_used: {summary.get('similarity_groups_used', 0)}")
    print(f"- ungrouped_llm_batches: {summary.get('ungrouped_llm_batches', 0)}")


def _reason_counts(items: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(items).items()))


def _unique_skipped_candidates(skipped_items: list[AICandidateReviewSkippedItem]) -> int:
    return len(
        {
            candidate_id
            for item in skipped_items
            for candidate_id in item.candidate_ids
            if candidate_id
        }
    )


def _unique_skipped_reason_counts(
    skipped_items: list[AICandidateReviewSkippedItem],
) -> dict[str, int]:
    unique_by_reason: dict[str, set[str]] = {}
    for item in skipped_items:
        candidate_ids = [candidate_id for candidate_id in item.candidate_ids if candidate_id]
        if not candidate_ids:
            continue
        unique_by_reason.setdefault(item.reason_code, set()).update(candidate_ids)
    return {
        reason_code: len(candidate_ids)
        for reason_code, candidate_ids in sorted(unique_by_reason.items())
    }


def _llm_relation_counts(review_inputs: list[AICandidateReviewInput]) -> dict[str, int]:
    return _reason_counts(
        [
            similarity.relation_type
            for item in review_inputs
            for similarity in item.similarities
        ]
    )


def _build_ai_review_input_summary(
    *,
    review_inputs: list[AICandidateReviewInput],
    context_review_items: list[AICandidateManualReviewItem],
    singleton_candidate_items: list[AICandidateManualReviewItem],
    manual_review_items: list[AICandidateManualReviewItem],
    skipped_items: list[AICandidateReviewSkippedItem],
) -> dict[str, object]:
    queue_counts = _reason_counts(
        [item.queue_type or "unknown" for item in review_inputs]
        + [item.queue_type for item in context_review_items]
        + [item.queue_type for item in singleton_candidate_items]
        + [item.queue_type for item in manual_review_items]
    )
    return {
        "llm_inputs": len(review_inputs),
        "context_review_items": len(context_review_items),
        "singleton_candidate_items": len(singleton_candidate_items),
        "manual_review_items": len(manual_review_items),
        "skipped_items": len(skipped_items),
        "unique_skipped_candidates": _unique_skipped_candidates(skipped_items),
        "llm_candidates_included": sum(len(item.candidates) for item in review_inputs),
        "context_candidates_included": sum(
            len(item.candidates) for item in context_review_items
        ),
        "singleton_candidates_included": sum(
            len(item.candidates) for item in singleton_candidate_items
        ),
        "manual_candidates_included": sum(
            len(item.candidates) for item in manual_review_items
        ),
        "similarity_groups_used": sum(1 for item in review_inputs if item.group_id is not None),
        "ungrouped_llm_batches": sum(1 for item in review_inputs if item.group_id is None),
        "skipped_reason_counts": _reason_counts(
            [item.reason_code for item in skipped_items]
        ),
        "unique_skipped_reason_counts": _unique_skipped_reason_counts(skipped_items),
        "manual_reason_counts": _reason_counts(
            [item.reason_code for item in manual_review_items]
        ),
        "context_reason_counts": _reason_counts(
            [item.reason_code for item in context_review_items]
        ),
        "singleton_reason_counts": _reason_counts(
            [item.reason_code for item in singleton_candidate_items]
        ),
        "llm_relation_counts": _llm_relation_counts(review_inputs),
        "queue_type_counts": queue_counts,
    }


def _print_ai_suggestion_validation_summary(summary: Mapping[str, object]) -> None:
    print("AI suggestion validation result:")
    print(f"- batches: {summary.get('batches', 0)}")
    print(f"- valid_batches: {summary.get('valid_batches', 0)}")
    print(f"- partial_batches: {summary.get('partial_batches', 0)}")
    print(f"- invalid_batches: {summary.get('invalid_batches', 0)}")
    print(f"- empty_suggestion_batches: {summary.get('empty_suggestion_batches', 0)}")
    print(f"- accepted_suggestions: {summary.get('accepted_suggestions', 0)}")
    print(f"- invalid_items: {summary.get('invalid_items', 0)}")


def _print_registry_patch_summary(patches: list[RegistryPatch]) -> None:
    print("Registry patch result:")
    print(f"- patches: {len(patches)}")
    for patch in patches:
        print(f"- {patch.patch_id}: {patch.action}")


def _print_registry_validation_summary(errors: list[str]) -> None:
    print("Registry validation result:")
    print(f"- errors: {len(errors)}")
    for error in errors:
        print(f"- {error}")


def _print_resolved_concepts_summary(items: list[ResolvedConcept]) -> None:
    print("Concept resolution result:")
    print(f"- resolved_items: {len(items)}")
    for item in items:
        local_label = f", local={item.local_concept_id}" if item.local_concept_id else ""
        print(
            "- "
            f"{item.candidate_id}: {item.surface} -> {item.resolved_concept_id} "
            f"({item.resolution_reason}, confidence={item.confidence:.2f}{local_label})"
        )


def _format_named_counts(items: Iterable[tuple[object, int]]) -> str:
    formatted = sorted((str(key), value) for key, value in items)
    if not formatted:
        return "-"
    return ", ".join(f"{key}={value}" for key, value in formatted)


def _count_patch_actions_by_ids(
    patches: list[ImprovementPatch],
    patch_ids: list[str],
) -> dict[str, int]:
    patch_id_set = set(patch_ids)
    return dict(
        sorted(
            Counter(
                patch.action for patch in patches if patch.patch_id in patch_id_set
            ).items()
        )
    )


def _print_improvement_review_summary(items: list[ImprovementReviewItem]) -> None:
    target_counts = Counter(item.target_type for item in items)
    finding_counts = Counter(item.finding_type or item.source_type for item in items)
    action_counts = Counter(
        action
        for item in items
        for action in item.recommended_actions
    )
    print("Improvement review result:")
    print(f"- review_items: {len(items)}")
    print(f"- target_counts: {_format_named_counts(target_counts.items())}")
    print(f"- finding_counts: {_format_named_counts(finding_counts.items())}")
    print(f"- recommended_action_counts: {_format_named_counts(action_counts.items())}")
    for item in items[:5]:
        print(f"- {item.review_id}: {item.title} -> {item.target_type}")


def _print_improvement_patch_summary(patches: list[ImprovementPatch]) -> None:
    action_counts = Counter(patch.action for patch in patches)
    target_counts = Counter(patch.target_type for patch in patches)
    print("Improvement patch result:")
    print(f"- patches: {len(patches)}")
    print(f"- action_counts: {_format_named_counts(action_counts.items())}")
    print(f"- target_counts: {_format_named_counts(target_counts.items())}")
    for patch in patches[:5]:
        print(f"- {patch.patch_id}: {patch.action} -> {patch.target_type}")


def _print_improvement_apply_summary(
    patches: list[ImprovementPatch],
    summary: Mapping[str, object],
    *,
    history_path: Path | None = None,
    rerun_output_dir: Path | None = None,
) -> None:
    applied_patch_ids = summary.get("applied_patch_ids", [])
    skipped_patch_ids = summary.get("skipped_patch_ids", [])
    created_issue_ids = summary.get("created_issue_ids", [])
    validation_errors = summary.get("validation_errors", [])
    warnings = summary.get("warnings", [])
    applied_count = len(applied_patch_ids) if isinstance(applied_patch_ids, list) else 0
    skipped_count = len(skipped_patch_ids) if isinstance(skipped_patch_ids, list) else 0
    created_issue_count = len(created_issue_ids) if isinstance(created_issue_ids, list) else 0
    error_count = len(validation_errors) if isinstance(validation_errors, list) else 0
    warning_count = len(warnings) if isinstance(warnings, list) else 0
    applied_action_counts = (
        _count_patch_actions_by_ids(patches, applied_patch_ids)
        if isinstance(applied_patch_ids, list)
        else {}
    )
    skipped_action_counts = (
        _count_patch_actions_by_ids(patches, skipped_patch_ids)
        if isinstance(skipped_patch_ids, list)
        else {}
    )
    print("Improvement apply result:")
    print(f"- dry_run: {summary.get('dry_run')}")
    print(f"- applied_patch_ids: {applied_count}")
    print(f"- applied_action_counts: {_format_named_counts(applied_action_counts.items())}")
    print(f"- skipped_patch_ids: {skipped_count}")
    print(f"- skipped_action_counts: {_format_named_counts(skipped_action_counts.items())}")
    print(f"- created_issue_ids: {created_issue_count}")
    print(f"- warnings: {warning_count}")
    print(f"- validation_errors: {error_count}")
    rerun_summary = summary.get("rerun_summary", {})
    if isinstance(rerun_summary, Mapping) and rerun_summary:
        print(
            "- rerun_gap_findings: "
            f"{rerun_summary.get('before_gap_findings', 0)} -> "
            f"{rerun_summary.get('after_gap_findings', 0)}"
        )
        print(
            "- rerun_total_findings: "
            f"{rerun_summary.get('before_total_findings', 0)} -> "
            f"{rerun_summary.get('after_total_findings', 0)}"
        )
        print(f"- finding_reduction: {rerun_summary.get('finding_reduction', 0)}")
        print(f"- total_finding_reduction: {rerun_summary.get('total_finding_reduction', 0)}")
    if history_path is not None:
        print(f"- history_file: {history_path}")
    if rerun_output_dir is not None:
        print(f"- rerun_output_dir: {rerun_output_dir}")
    if isinstance(warnings, list):
        for warning in warnings[:5]:
            print(f"- warning: {warning}")
    if isinstance(validation_errors, list):
        for error in validation_errors[:5]:
            print(f"- validation_error: {error}")


def _analyze_ast_quality_from_args(args: argparse.Namespace) -> AstQualityReport:
    if args.ast_file is None or args.fragments_file is None:
        raise SystemExit("--ast-file and --fragments-file are required for ast quality rerun")
    rules = _load_ast_quality_rules(Path(args.ast_file))
    analysis_fragments = _load_model_list(Path(args.fragments_file), AnalysisFragment)
    spec_knowledge_nodes = (
        _load_model_list(Path(args.spec_knowledge_file), SpecKnowledgeNode)
        if args.spec_knowledge_file
        else []
    )
    fallback_queue = (
        _load_model_list(Path(args.fallback_queue_file), QueueItem)
        if args.fallback_queue_file
        else []
    )
    review_queue = (
        _load_model_list(Path(args.review_queue_file), QueueItem)
        if args.review_queue_file
        else []
    )
    concept_registry_path = args.concept_registry or args.registry
    profile_path = args.profile or args.document_profile
    concept_registry = (
        ConceptRegistryRepository().load(Path(concept_registry_path))
        if concept_registry_path
        else None
    )
    effective_profile = None
    if profile_path:
        profile_repository = ProfileRepository()
        base_profile = profile_repository.load_base(Path(args.base_profile))
        effective_profile = EffectiveProfileService(profile_repository).resolve(
            base_profile=base_profile,
            profile_path=Path(profile_path),
        )
    ast_quality_policy = (
        EnginePolicyRepository().load_ast_quality_policy(Path(args.quality_policy))
        if args.quality_policy
        else None
    )
    return AstQualityAnalyzer(ast_quality_policy=ast_quality_policy).analyze(
        rules=rules,
        analysis_fragments=analysis_fragments,
        spec_knowledge_nodes=spec_knowledge_nodes,
        fallback_queue=fallback_queue,
        review_queue=review_queue,
        concept_registry=concept_registry,
        effective_profile=effective_profile,
    )

def _effective_profile_summary(effective_profile: EffectiveProfile) -> dict[str, object]:
    return {
        "effective_profile_id": effective_profile.profile_id,
        "source_profile_ids": list(effective_profile.source_profile_ids),
        "protected_phrases": len(effective_profile.ai_candidate_review.protected_phrases),
        "context_terms": len(effective_profile.ai_candidate_review.context_terms),
        "suppressed_terms": len(effective_profile.ai_candidate_review.suppressed_terms),
        "manual_terms": len(effective_profile.ai_candidate_review.manual_terms),
    }


def main() -> None:
    """最小の手動確認用 CLI。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "extract",
            "import-external-document",
            "bootstrap",
            "analysis-session",
            "bootstrap-profile",
            "promote-profile-terms",
            "compile-draft",
            "evaluate-draft",
            "apply-approved",
            "build-ai-review-input",
            "compile-split-suggestions",
            "run-ai-candidate-review",
            "validate-ai-suggestions",
            "validate-profiles",
            "diff-documents",
            "generate-registry-patches",
            "validate-registry-patches",
            "apply-registry-patches",
            "resolve-concepts",
            "analyze-ast-quality",
            "build-improvement-review",
            "generate-improvement-patches",
            "validate-improvement-patches",
            "apply-improvement-patches",
        ],
    )
    parser.add_argument("text", nargs="?", default="")
    parser.add_argument(
        "--base-profile",
        default=str(RESOURCES_DIR / "profiles" / "base_profile.json"),
    )
    parser.add_argument(
        "--document-profile",
        default=str(RESOURCES_DIR / "profiles" / "domains" / "default_domain_profile.json"),
    )
    parser.add_argument(
        "--concepts",
        default=str(RESOURCES_DIR / "concepts" / "default_concepts.json"),
    )
    parser.add_argument(
        "--results",
        default=str(RESOURCES_DIR / "results" / "default_results.json"),
    )
    parser.add_argument(
        "--templates",
        default=str(RESOURCES_DIR / "templates" / "default_templates.json"),
    )
    parser.add_argument(
        "--concept-seed",
        default=None,
    )
    parser.add_argument("--normalization-dir")
    parser.add_argument("--bootstrap-dir")
    parser.add_argument("--output-dir")
    parser.add_argument("--sessions-root")
    parser.add_argument("--session-label")
    parser.add_argument("--profiles-root")
    parser.add_argument("--domain-profile")
    parser.add_argument("--document-profile-output")
    parser.add_argument("--source-profile")
    parser.add_argument("--target-domain-profile")
    parser.add_argument(
        "--term-type",
        choices=[
            "protected_phrases",
            "protected_singleton_terms",
            "contextual_protected_terms",
            "context_terms",
            "suppressed_terms",
            "manual_terms",
        ],
    )
    parser.add_argument("--terms")
    parser.add_argument("--tmp-resource-dir")
    parser.add_argument("--old")
    parser.add_argument("--new")
    parser.add_argument("--old-resources")
    parser.add_argument("--new-resources")
    parser.add_argument("--input-file")
    parser.add_argument("--ast-file")
    parser.add_argument("--fragments-file")
    parser.add_argument("--spec-knowledge-file")
    parser.add_argument("--fallback-queue-file")
    parser.add_argument("--review-queue-file")
    parser.add_argument("--suggestions")
    parser.add_argument("--registry")
    parser.add_argument("--concept-registry")
    parser.add_argument("--profile")
    parser.add_argument("--patch-dir")
    parser.add_argument("--quality-policy")
    parser.add_argument("--candidates")
    parser.add_argument("--output")
    parser.add_argument("--issues-file")
    parser.add_argument("--history-file")
    parser.add_argument("--review-input-file")
    parser.add_argument("--split-input-file")
    parser.add_argument("--prompt-file")
    parser.add_argument("--backend")
    parser.add_argument("--model")
    parser.add_argument("--ollama-url")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument("--max-candidates-per-input", type=int, default=10)
    parser.add_argument("--max-inputs", type=int)
    parser.add_argument("--queue", choices=["merge", "split", "context", "manual", "all"])
    parser.add_argument("--include-split-llm", action="store_true")
    parser.add_argument("--include-manual-llm", action="store_true")
    parser.add_argument(
        "--exclude-queue",
        action="append",
        choices=["merge", "split", "context", "manual"],
        default=[],
    )
    parser.add_argument("--include-candidates", action="store_true")
    parser.add_argument("--run-extract", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    source_ref, source_text = _load_source_text(args.text)

    if args.command == "diff-documents":
        if args.old is None or args.new is None or args.output_dir is None:
            raise SystemExit("--old, --new and --output-dir are required for diff-documents")
        old_source_ref, old_source_text = _load_source_text(args.old)
        new_source_ref, new_source_text = _load_source_text(args.new)
        old_root = _resolve_resource_root(args.old_resources)
        new_root = _resolve_resource_root(args.new_resources)
        result = DocumentDiffPipeline().diff(
            old_source_ref=old_source_ref,
            old_source_text=old_source_text,
            new_source_ref=new_source_ref,
            new_source_text=new_source_text,
            old_base_profile_path=_resource_file(old_root, "profiles", "base_profile.json"),
            old_document_profile_path=Path(args.document_profile),
            old_concepts_path=_resource_file(old_root, "concepts", "default_concepts.json"),
            old_results_path=_resource_file(old_root, "results", "default_results.json"),
            old_templates_path=_resource_file(old_root, "templates", "default_templates.json"),
            new_base_profile_path=_resource_file(new_root, "profiles", "base_profile.json"),
            new_document_profile_path=Path(args.document_profile),
            new_concepts_path=_resource_file(new_root, "concepts", "default_concepts.json"),
            new_results_path=_resource_file(new_root, "results", "default_results.json"),
            new_templates_path=_resource_file(new_root, "templates", "default_templates.json"),
        )
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "fragment_diffs.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in result.fragment_diffs],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ast_diffs.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in result.ast_diffs],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "document_diff_summary.json").write_text(
            json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        _print_document_diff_summary(result.summary)
        return

    if args.command == "generate-registry-patches":
        if args.suggestions is None or args.registry is None or args.output_dir is None:
            raise SystemExit(
                "--suggestions, --registry and --output-dir are required for "
                "generate-registry-patches"
            )
        suggestion_batches = _load_model_list(Path(args.suggestions), AICandidateSuggestionBatch)
        registry = ConceptRegistryRepository().load(Path(args.registry))
        concept_candidates = (
            _load_model_list(Path(args.candidates), ConceptCandidate)
            if args.candidates
            else None
        )
        patches = RegistryPatchGeneratorService().generate(
            suggestion_batches,
            registry,
            concept_candidates=concept_candidates,
        )
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        for patch in patches:
            (output_dir / f"{patch.patch_id}.json").write_text(
                json.dumps(patch.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        _print_registry_patch_summary(patches)
        return

    if args.command == "validate-registry-patches":
        if args.registry is None or args.patch_dir is None:
            raise SystemExit(
                "--registry and --patch-dir are required for validate-registry-patches"
            )
        registry = ConceptRegistryRepository().load(Path(args.registry))
        patches = [
            RegistryPatch.model_validate(json.loads(path.read_text(encoding="utf-8")))
            for path in sorted(Path(args.patch_dir).glob("*.json"))
        ]
        service = ConceptRegistryService()
        errors = [
            *service.validate_patches(registry, patches),
            *service.validate_registry(service.apply_patches(registry, patches)),
        ]
        _print_registry_validation_summary(errors)
        return

    if args.command == "apply-registry-patches":
        if args.registry is None or args.patch_dir is None or args.output is None:
            raise SystemExit(
                "--registry, --patch-dir and --output are required for apply-registry-patches"
            )
        repository = ConceptRegistryRepository()
        registry = repository.load(Path(args.registry))
        patches = [
            RegistryPatch.model_validate(json.loads(path.read_text(encoding="utf-8")))
            for path in sorted(Path(args.patch_dir).glob("*.json"))
        ]
        service = ConceptRegistryService()
        errors = [
            *service.validate_patches(registry, patches),
            *service.validate_registry(service.apply_patches(registry, patches)),
        ]
        if errors:
            _print_registry_validation_summary(errors)
            raise SystemExit(1)
        updated = service.apply_patches(registry, patches)
        repository.save(Path(args.output), updated)
        _print_registry_patch_summary(patches)
        return

    if args.command == "resolve-concepts":
        if args.candidates is None or args.registry is None or args.output is None:
            raise SystemExit(
                "--candidates, --registry and --output are required for resolve-concepts"
            )
        candidates = _load_model_list(Path(args.candidates), ConceptCandidate)
        registry = ConceptRegistryRepository().load(Path(args.registry))
        resolved = ConceptRegistryResolver().resolve_candidates(candidates, registry)
        Path(args.output).write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in resolved],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        _print_resolved_concepts_summary(resolved)
        return

    if args.command == "analyze-ast-quality":
        if args.ast_file is None or args.fragments_file is None or args.output_dir is None:
            raise SystemExit(
                "--ast-file, --fragments-file and --output-dir are required for "
                "analyze-ast-quality"
            )
        report = _analyze_ast_quality_from_args(args)
        _write_ast_quality_outputs(Path(args.output_dir), report)
        _print_ast_quality_summary(report)
        return

    if args.command == "build-improvement-review":
        if args.input_file is None or args.output_dir is None:
            raise SystemExit(
                "--input-file and --output-dir are required for build-improvement-review"
            )
        report = AstQualityReport.model_validate(
            json.loads(Path(args.input_file).read_text(encoding="utf-8"))
        )
        spec_knowledge_nodes = (
            _load_model_list(Path(args.spec_knowledge_file), SpecKnowledgeNode)
            if args.spec_knowledge_file
            else []
        )
        items = ImprovementReviewBuilderService().build(
            findings=[*report.gap_findings, *report.consistency_findings],
            spec_knowledge_nodes=spec_knowledge_nodes,
        )
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "improvement_review_items.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in items],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        _print_improvement_review_summary(items)
        return

    if args.command == "generate-improvement-patches":
        if args.review_input_file is None or args.input_file is None or args.output_dir is None:
            raise SystemExit(
                "--review-input-file, --input-file and --output-dir are required for "
                "generate-improvement-patches"
            )
        review_items = _load_model_list(Path(args.review_input_file), ImprovementReviewItem)
        decisions = _load_model_list(Path(args.input_file), ReviewDecision)
        improvement_patches = ImprovementPatchGeneratorService().generate(review_items, decisions)
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        for improvement_patch in improvement_patches:
            (output_dir / f"{improvement_patch.patch_id}.json").write_text(
                json.dumps(improvement_patch.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        _print_improvement_patch_summary(improvement_patches)
        return

    if args.command == "validate-improvement-patches":
        if args.patch_dir is None:
            raise SystemExit("--patch-dir is required for validate-improvement-patches")
        improvement_patches = [
            ImprovementPatch.model_validate(json.loads(path.read_text(encoding="utf-8")))
            for path in sorted(Path(args.patch_dir).glob("*.json"))
        ]
        errors = ImprovementPatchApplyService().validate(
            patches=improvement_patches,
            concept_registry_path=Path(args.registry) if args.registry else None,
            templates_path=Path(args.templates) if args.templates else None,
            document_profile_path=Path(args.document_profile) if args.document_profile else None,
            issues_path=Path(args.issues_file) if args.issues_file else None,
        )
        _print_registry_validation_summary(errors)
        return

    if args.command == "apply-improvement-patches":
        if args.patch_dir is None:
            raise SystemExit("--patch-dir is required for apply-improvement-patches")
        improvement_patches = [
            ImprovementPatch.model_validate(json.loads(path.read_text(encoding="utf-8")))
            for path in sorted(Path(args.patch_dir).glob("*.json"))
        ]
        improvement_apply_service = ImprovementPatchApplyService()
        before_report = None
        after_report = None
        auto_rerun = bool(args.write and args.ast_file and args.fragments_file)
        if args.input_file:
            before_report = AstQualityReport.model_validate(
                json.loads(Path(args.input_file).read_text(encoding="utf-8"))
            )
        elif auto_rerun:
            before_report = _analyze_ast_quality_from_args(args)
        if args.output and not auto_rerun:
            after_report = AstQualityReport.model_validate(
                json.loads(Path(args.output).read_text(encoding="utf-8"))
            )
        improvement_summary = improvement_apply_service.apply(
            patches=improvement_patches,
            concept_registry_path=Path(args.registry) if args.registry else None,
            spec_knowledge_path=(
                Path(args.spec_knowledge_file) if args.spec_knowledge_file else None
            ),
            ast_quality_policy_path=Path(args.quality_policy) if args.quality_policy else None,
            templates_path=Path(args.templates) if args.templates else None,
            document_profile_path=Path(args.document_profile) if args.document_profile else None,
            issues_path=Path(args.issues_file) if args.issues_file else None,
            history_path=Path(args.history_file) if args.history_file else None,
            write=args.write,
            before_report=before_report if after_report is not None else None,
            after_report=after_report,
        )
        rerun_output_dir = None
        if auto_rerun and before_report is not None:
            rerun_report = _analyze_ast_quality_from_args(args)
            improvement_summary.rerun_summary = improvement_apply_service.build_rerun_summary(
                before_report,
                rerun_report,
            )
            if args.output_dir:
                rerun_output_dir = Path(args.output_dir)
                _write_ast_quality_outputs(rerun_output_dir, rerun_report)
        _print_improvement_apply_summary(
            improvement_patches,
            improvement_summary.model_dump(mode="json"),
            history_path=Path(args.history_file) if args.history_file else None,
            rerun_output_dir=rerun_output_dir,
        )
        return

    if args.command == "import-external-document":
        if args.input_file is None or args.output_dir is None:
            raise SystemExit(
                "--input-file and --output-dir are required for import-external-document"
            )
        payload = ExternalDocumentPayload.model_validate(
            json.loads(Path(args.input_file).read_text(encoding="utf-8"))
        )
        adapted = ExternalDocumentAdapter().adapt(payload)
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "document_parse_result.json").write_text(
            json.dumps(
                adapted.document_parse_result.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "document_blocks.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in adapted.document_parse_result.blocks],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "raw_fragments.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in adapted.raw_fragments],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "analysis_fragments.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in adapted.analysis_fragments],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "adapter_summary.json").write_text(
            json.dumps(adapted.summary.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (output_dir / "adapter_diagnostics.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in adapted.diagnostics],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        if args.run_extract:
            extraction_result = ExtractionPipeline().extract_from_adapted_document(
                adapted,
                base_profile_path=Path(args.base_profile),
                document_profile_path=Path(args.document_profile),
                concepts_path=Path(args.concepts),
                concept_registry_path=(
                    Path(args.concept_registry or args.registry)
                    if (args.concept_registry or args.registry)
                    else None
                ),
                results_path=Path(args.results),
                templates_path=Path(args.templates),
                normalization_dir=Path(args.normalization_dir) if args.normalization_dir else None,
            )
            _write_extraction_outputs(output_dir, extraction_result)
        _print_external_adapter_summary(adapted.summary.model_dump(mode="json"))
        return

    if args.command == "extract":
        # MVP では抽出結果をそのまま JSON で確認できれば十分。
        extract_pipeline = ExtractionPipeline()
        extraction_result = extract_pipeline.extract(
            source_ref=source_ref,
            source_text=source_text,
            base_profile_path=Path(args.base_profile),
            document_profile_path=Path(args.document_profile),
            concepts_path=Path(args.concepts),
            concept_registry_path=(
                Path(args.concept_registry or args.registry)
                if (args.concept_registry or args.registry)
                else None
            ),
            results_path=Path(args.results),
            templates_path=Path(args.templates),
            normalization_dir=Path(args.normalization_dir) if args.normalization_dir else None,
        )
        if args.output_dir:
            _write_extraction_outputs(Path(args.output_dir), extraction_result)
        print(
            json.dumps(
                extraction_result.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if args.command == "build-ai-review-input":
        if args.bootstrap_dir is None or args.output_dir is None:
            raise SystemExit(
                "--bootstrap-dir and --output-dir are required for build-ai-review-input"
            )
        (
            concept_candidates,
            bootstrap_review_items,
            candidate_similarities,
            candidate_similarity_groups,
        ) = _load_bootstrap_review_inputs(Path(args.bootstrap_dir))
        profile_repository = ProfileRepository()
        base_profile = profile_repository.load_base(Path(args.base_profile))
        effective_profile = EffectiveProfileService(profile_repository).resolve(
            base_profile=base_profile,
            profile_path=Path(args.document_profile),
        )
        review_artifacts = AICandidateReviewInputBuilder(
            max_candidates_per_input=args.max_candidates_per_input,
            contextual_merge_blocklist=list(
                effective_profile.ai_candidate_review.contextual_merge_blocklist
            ),
            protected_phrases=list(effective_profile.ai_candidate_review.protected_phrases),
            protected_singleton_terms=list(
                effective_profile.ai_candidate_review.protected_singleton_terms
            ),
            contextual_protected_terms=list(
                effective_profile.ai_candidate_review.contextual_protected_terms
            ),
            context_terms=list(effective_profile.ai_candidate_review.context_terms),
            suppressed_terms=list(effective_profile.ai_candidate_review.suppressed_terms),
            manual_terms=list(effective_profile.ai_candidate_review.manual_terms),
        ).build_review_artifacts(
            concept_candidates=concept_candidates,
            review_items=bootstrap_review_items,
            similarities=candidate_similarities,
            similarity_groups=candidate_similarity_groups,
            max_inputs=args.max_inputs,
        )
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "ai_review_inputs.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_review_inputs
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_manual_review_items.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_manual_review_items
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_merge_review_inputs.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_merge_review_inputs
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_split_review_inputs.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_split_review_inputs
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_context_review_items.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_context_review_items
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_singleton_candidate_items.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_singleton_candidate_items
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_suppressed_items.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_suppressed_items
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_product_conflict_items.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_product_conflict_items
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_review_input_skipped.json").write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in review_artifacts.ai_review_input_skipped
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        summary = _build_ai_review_input_summary(
            review_inputs=review_artifacts.ai_review_inputs,
            context_review_items=review_artifacts.ai_context_review_items,
            singleton_candidate_items=review_artifacts.ai_singleton_candidate_items,
            manual_review_items=review_artifacts.ai_manual_review_items,
            skipped_items=review_artifacts.ai_review_input_skipped,
        )
        summary["effective_profile"] = _effective_profile_summary(effective_profile)
        (output_dir / "ai_review_input_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (output_dir / "ai_review_queue_summary.json").write_text(
            json.dumps(review_artifacts.ai_review_queue_summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        _print_ai_review_input_summary(summary)
        return

    if args.command == "validate-ai-suggestions":
        if args.input_file is None or args.review_input_file is None or args.output_dir is None:
            raise SystemExit(
                "--input-file, --review-input-file and --output-dir are required for "
                "validate-ai-suggestions"
            )
        review_inputs = _load_model_list(Path(args.review_input_file), AICandidateReviewInput)
        validated = AICandidateSuggestionValidator().validate_json(
            Path(args.input_file).read_text(encoding="utf-8"),
            review_inputs=review_inputs,
        )
        validation_output_dir = Path(args.output_dir)
        validation_output_dir.mkdir(parents=True, exist_ok=True)
        (validation_output_dir / "ai_suggestions_validated.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in validated],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        validation_summary = {
            "batches": len(validated),
            "valid_batches": sum(1 for item in validated if item.status == "valid"),
            "partial_batches": sum(1 for item in validated if item.status == "partial"),
            "invalid_batches": sum(1 for item in validated if item.status == "invalid"),
            "empty_suggestion_batches": sum(
                1
                for item in validated
                if any(
                    invalid_item.get("kind") == "empty_suggestions"
                    for invalid_item in item.invalid_items
                )
            ),
            "accepted_suggestions": sum(len(item.suggestions) for item in validated),
            "invalid_items": sum(len(item.invalid_items) for item in validated),
        }
        (validation_output_dir / "ai_suggestion_validation_summary.json").write_text(
            json.dumps(validation_summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        _print_ai_suggestion_validation_summary(validation_summary)
        return

    if args.command == "run-ai-candidate-review":
        run_ai_candidate_review_command(args)
        return

    if args.command == "analysis-session":
        run_analysis_session_command(args)
        return

    if args.command == "compile-split-suggestions":
        compile_split_suggestions_command(args)
        return

    if args.command == "bootstrap-profile":
        bootstrap_profile_command(args)
        return

    if args.command == "validate-profiles":
        validate_profiles_command(args)
        return

    if args.command == "promote-profile-terms":
        promote_profile_terms_command(args)
        return

    bootstrap_pipeline = ResourceBootstrapPipeline()
    if args.command == "bootstrap":
        bootstrap_result = bootstrap_pipeline.bootstrap(
            source_ref=source_ref,
            source_text=source_text,
            base_profile_path=Path(args.base_profile),
            document_profile_path=Path(args.document_profile),
            concepts_path=Path(args.concepts),
            results_path=Path(args.results),
            templates_path=Path(args.templates),
            normalization_dir=Path(args.normalization_dir) if args.normalization_dir else None,
            concept_seed_path=Path(args.concept_seed) if args.concept_seed else None,
            output_dir=Path(args.output_dir) if args.output_dir else None,
        )
        print("Bootstrap result:")
        print(f"- concept_candidates: {len(bootstrap_result.concept_candidates)}")
        print(f"- candidate_similarities: {len(bootstrap_result.candidate_similarities)}")
        print(
            "- candidate_similarity_groups: "
            f"{len(bootstrap_result.candidate_similarity_groups)}"
        )
        print(f"- result_candidates: {len(bootstrap_result.result_candidates)}")
        print(f"- template_candidates: {len(bootstrap_result.template_candidates)}")
        print(f"- profile_rule_candidates: {len(bootstrap_result.profile_rule_candidates)}")
        print(f"- review_items: {len(bootstrap_result.review_items)}")
        return

    if args.command == "compile-draft":
        if args.bootstrap_dir is None or args.output_dir is None:
            raise SystemExit("--bootstrap-dir and --output-dir are required for compile-draft")
        compiled = BootstrapDraftCompiler().compile(
            bootstrap_dir=Path(args.bootstrap_dir),
            output_dir=Path(args.output_dir),
            concepts_path=Path(args.concepts),
            results_path=Path(args.results),
            templates_path=Path(args.templates),
            document_profile_path=Path(args.document_profile),
            include_candidate_statuses=_include_statuses(args.include_candidates),
        )
        print("Compiled draft resources:")
        print(f"- concepts: {compiled.concepts_path}")
        print(f"- results: {compiled.results_path}")
        print(f"- templates: {compiled.templates_path}")
        print(f"- document_profile: {compiled.document_profile_path}")
        if compiled.notes:
            print("- notes:")
            for note in compiled.notes:
                print(f"  - {note}")
        return

    if args.command == "evaluate-draft":
        if args.bootstrap_dir is None or args.tmp_resource_dir is None:
            raise SystemExit(
                "--bootstrap-dir and --tmp-resource-dir are required for evaluate-draft"
            )
        evaluation_result = DraftEvaluationService().evaluate(
            source_ref=source_ref,
            source_text=source_text,
            bootstrap_dir=Path(args.bootstrap_dir),
            tmp_resource_dir=Path(args.tmp_resource_dir),
            base_profile_path=Path(args.base_profile),
            document_profile_path=Path(args.document_profile),
            concepts_path=Path(args.concepts),
            results_path=Path(args.results),
            templates_path=Path(args.templates),
            include_candidate_statuses=_include_statuses(args.include_candidates),
        )
        _print_evaluation_result(evaluation_result)
        return

    if args.command == "apply-approved":
        if args.bootstrap_dir is None:
            raise SystemExit("--bootstrap-dir is required for apply-approved")
        apply_result = ApprovedResourceApplyService().apply(
            bootstrap_dir=Path(args.bootstrap_dir),
            concepts_path=Path(args.concepts),
            results_path=Path(args.results),
            templates_path=Path(args.templates),
            document_profile_path=Path(args.document_profile),
            write=args.write,
        )
        _print_apply_result(apply_result)


if __name__ == "__main__":
    main()
