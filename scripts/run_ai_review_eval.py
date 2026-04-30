#!/usr/bin/env python3
import argparse
import json
from pathlib import Path

from semantic_dsl_lab.services.ai_candidate_review_eval_service import (
    AICandidateReviewEvalService,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--queue", choices=["default", "merge", "split", "all"], default="split")
    parser.add_argument("--backend", choices=["mock", "ollama"], default="ollama")
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--prompt-file", default="prompts/ai_candidate_review_prompt.md")
    parser.add_argument(
        "--document-profile",
        default="resources/profiles/login_document_profile.json",
    )
    parser.add_argument("--base-profile", default="resources/profiles/base_profile.json")
    parser.add_argument("--concepts", default="resources/concepts/login_concepts.json")
    parser.add_argument("--results", default="resources/results/default_results.json")
    parser.add_argument("--templates", default="resources/templates/default_templates.json")
    parser.add_argument("--concept-seed")
    parser.add_argument("--max-candidates-per-input", type=int, default=10)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument("--ollama-url", default="http://localhost:11434/api/generate")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()

    summary = AICandidateReviewEvalService().run(
        source_path=Path(args.source),
        output_dir=Path(args.output_dir),
        queue=args.queue,
        backend_name=args.backend,
        model=args.model,
        prompt_path=Path(args.prompt_file),
        document_profile_path=Path(args.document_profile),
        base_profile_path=Path(args.base_profile),
        concepts_path=Path(args.concepts),
        results_path=Path(args.results),
        templates_path=Path(args.templates),
        concept_seed_path=Path(args.concept_seed) if args.concept_seed else None,
        max_candidates_per_input=args.max_candidates_per_input,
        max_retries=args.max_retries,
        ollama_url=args.ollama_url,
        timeout=args.timeout,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
