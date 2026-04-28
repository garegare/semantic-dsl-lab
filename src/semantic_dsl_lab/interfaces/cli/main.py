import argparse
import json
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.bootstrap import ApplyResult, DraftEvaluationResult
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline
from semantic_dsl_lab.services.approved_resource_apply_service import (
    ApprovedResourceApplyService,
)
from semantic_dsl_lab.services.bootstrap_draft_compiler import BootstrapDraftCompiler
from semantic_dsl_lab.services.draft_evaluation_service import DraftEvaluationService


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
    print(f"- skipped: {len(result.skipped)}")
    print(f"- conflicts: {len(result.conflicts)}")
    print(f"- warnings: {len(result.warnings)}")
    for label, values in (
        ("applied concept ids", result.applied_concepts),
        ("applied result ids", result.applied_results),
        ("applied template ids", result.applied_templates),
        ("applied profile rule ids", result.applied_profile_rules),
        ("skipped details", result.skipped),
        ("conflicts", result.conflicts),
        ("warnings", result.warnings),
    ):
        if not values:
            continue
        print(f"- {label}:")
        for value in values:
            print(f"  - {value}")


def main() -> None:
    """最小の手動確認用 CLI。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "extract",
            "bootstrap",
            "compile-draft",
            "evaluate-draft",
            "apply-approved",
        ],
    )
    parser.add_argument("text", nargs="?", default="")
    parser.add_argument(
        "--base-profile",
        default=str(RESOURCES_DIR / "profiles" / "base_profile.json"),
    )
    parser.add_argument(
        "--document-profile",
        default=str(RESOURCES_DIR / "profiles" / "login_document_profile.json"),
    )
    parser.add_argument(
        "--concepts",
        default=str(RESOURCES_DIR / "concepts" / "login_concepts.json"),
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
    parser.add_argument("--bootstrap-dir")
    parser.add_argument("--output-dir")
    parser.add_argument("--tmp-resource-dir")
    parser.add_argument("--include-candidates", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    source_ref, source_text = _load_source_text(args.text)

    if args.command == "extract":
        # MVP では抽出結果をそのまま JSON で確認できれば十分。
        extract_pipeline = ExtractionPipeline()
        extraction_result = extract_pipeline.extract(
            source_ref=source_ref,
            source_text=source_text,
            base_profile_path=Path(args.base_profile),
            document_profile_path=Path(args.document_profile),
            concepts_path=Path(args.concepts),
            results_path=Path(args.results),
            templates_path=Path(args.templates),
        )
        print(
            json.dumps(
                extraction_result.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            )
        )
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
