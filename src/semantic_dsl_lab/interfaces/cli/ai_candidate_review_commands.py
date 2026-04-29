import json
from pathlib import Path

from semantic_dsl_lab.models.bootstrap import AICandidateReviewInput
from semantic_dsl_lab.services.ai_candidate_llm_runner import (
    AICandidateLLMBackend,
    AICandidateLLMRunner,
    MockAICandidateLLMBackend,
    OllamaAICandidateLLMBackend,
)


def run_ai_candidate_review_command(args: object) -> None:
    review_input_path = Path(_required_arg(args, "review_input_file"))
    prompt_path = Path(_required_arg(args, "prompt_file"))
    output_dir = Path(_required_arg(args, "output_dir"))
    review_inputs = _load_review_inputs(review_input_path)
    max_inputs = getattr(args, "max_inputs", None)
    if max_inputs is not None:
        review_inputs = review_inputs[:max_inputs]

    prompt_template = prompt_path.read_text(encoding="utf-8")
    backend_name = getattr(args, "backend", "mock")
    backend: AICandidateLLMBackend
    if backend_name == "mock":
        backend = MockAICandidateLLMBackend()
    elif backend_name == "ollama":
        model = _required_arg(args, "model")
        backend = OllamaAICandidateLLMBackend(
            model=model,
            url=getattr(args, "ollama_url", "http://localhost:11434/api/generate"),
            timeout=int(getattr(args, "timeout", 120)),
        )
    else:
        raise SystemExit(f"unsupported backend: {backend_name}")

    artifacts = AICandidateLLMRunner(
        backend=backend,
        max_retries=int(getattr(args, "max_retries", 1)),
    ).run(
        review_inputs=review_inputs,
        prompt_template=prompt_template,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        output_dir / "ai_llm_raw_responses.json",
        [item.model_dump(mode="json") for item in artifacts.raw_responses],
    )
    _write_json(output_dir / "ai_suggestions_repaired.json", artifacts.repaired_payloads)
    _write_json(
        output_dir / "ai_suggestions_validated.json",
        [item.model_dump(mode="json") for item in artifacts.validated_batches],
    )
    validation_summary = {
        "batches": len(artifacts.validated_batches),
        "valid_batches": sum(1 for item in artifacts.validated_batches if item.status == "valid"),
        "partial_batches": sum(
            1 for item in artifacts.validated_batches if item.status == "partial"
        ),
        "invalid_batches": sum(
            1 for item in artifacts.validated_batches if item.status == "invalid"
        ),
        "accepted_suggestions": sum(
            len(item.suggestions) for item in artifacts.validated_batches
        ),
        "invalid_items": sum(len(item.invalid_items) for item in artifacts.validated_batches),
        "empty_suggestion_batches": sum(
            1
            for item in artifacts.validated_batches
            if any(
                invalid_item.get("kind") == "empty_suggestions"
                for invalid_item in item.invalid_items
            )
        ),
    }
    _write_json(
        output_dir / "ai_suggestion_validation_summary.json",
        validation_summary,
    )
    _write_json(output_dir / "ai_llm_run_summary.json", artifacts.summary)
    print("AI candidate review run result:")
    print(f"- inputs_requested: {artifacts.summary.get('inputs_requested', 0)}")
    print(f"- raw_responses: {artifacts.summary.get('raw_responses', 0)}")
    print(f"- repair_success: {artifacts.summary.get('repair_success', 0)}")
    print(
        "- validation_valid_batches: "
        f"{artifacts.summary.get('validation_valid_batches', 0)}"
    )
    print(
        "- validation_partial_batches: "
        f"{artifacts.summary.get('validation_partial_batches', 0)}"
    )
    print(
        "- validation_invalid_batches: "
        f"{artifacts.summary.get('validation_invalid_batches', 0)}"
    )
    print(
        "- empty_suggestion_batches: "
        f"{artifacts.summary.get('empty_suggestion_batches', 0)}"
    )
    print(
        "- needs_manual_review_batches: "
        f"{artifacts.summary.get('needs_manual_review_batches', 0)}"
    )
    print(f"- retries_attempted: {artifacts.summary.get('retries_attempted', 0)}")
    print(
        "- retry_recovered_batches: "
        f"{artifacts.summary.get('retry_recovered_batches', 0)}"
    )
    print(f"- backend: {artifacts.summary.get('backend')}")
    print(f"- model: {artifacts.summary.get('model')}")


def _required_arg(args: object, name: str) -> str:
    value = getattr(args, name, None)
    if value is None:
        raise SystemExit(f"--{name.replace('_', '-')} is required for run-ai-candidate-review")
    return str(value)


def _load_review_inputs(path: Path) -> list[AICandidateReviewInput]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [AICandidateReviewInput.model_validate(item) for item in data]


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
