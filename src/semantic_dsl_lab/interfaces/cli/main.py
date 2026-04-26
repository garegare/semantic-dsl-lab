import argparse
import json
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


def main() -> None:
    """最小の手動確認用 CLI。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["extract"])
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
    args = parser.parse_args()

    if args.command == "extract":
        # MVP では抽出結果をそのまま JSON で確認できれば十分。
        pipeline = ExtractionPipeline()
        result = pipeline.extract(
            source_ref="CLI",
            source_text=args.text,
            base_profile_path=Path(args.base_profile),
            document_profile_path=Path(args.document_profile),
            concepts_path=Path(args.concepts),
            results_path=Path(args.results),
            templates_path=Path(args.templates),
        )
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
