import argparse
import json
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline


def _load_source_text(value: str) -> tuple[str, str]:
    path = Path(value)
    if path.exists():
        return str(path), path.read_text(encoding="utf-8")
    return "CLI", value


def main() -> None:
    """最小の手動確認用 CLI。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["extract", "bootstrap"])
    parser.add_argument("text")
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
        default=str(
            RESOURCES_DIR / "bootstrap" / "seeds" / "api_security_concept_seed.json"
        ),
    )
    parser.add_argument("--output-dir")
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
    bootstrap_result = bootstrap_pipeline.bootstrap(
        source_ref=source_ref,
        source_text=source_text,
        base_profile_path=Path(args.base_profile),
        document_profile_path=Path(args.document_profile),
        concepts_path=Path(args.concepts),
        results_path=Path(args.results),
        templates_path=Path(args.templates),
        concept_seed_path=Path(args.concept_seed),
        output_dir=Path(args.output_dir) if args.output_dir else None,
    )
    print("Bootstrap result:")
    print(f"- concept_candidates: {len(bootstrap_result.concept_candidates)}")
    print(f"- result_candidates: {len(bootstrap_result.result_candidates)}")
    print(f"- template_candidates: {len(bootstrap_result.template_candidates)}")
    print(f"- profile_rule_candidates: {len(bootstrap_result.profile_rule_candidates)}")
    print(f"- review_items: {len(bootstrap_result.review_items)}")


if __name__ == "__main__":
    main()
