import json
from collections.abc import Sequence
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.bootstrap import (
    AICandidateReviewInput,
    AICandidateSuggestionBatch,
)
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.ai_candidate_llm_runner import (
    AICandidateLLMBackend,
    AICandidateLLMRunner,
    MockAICandidateLLMBackend,
    OllamaAICandidateLLMBackend,
)
from semantic_dsl_lab.services.ai_candidate_split_suggestion_compiler import (
    AICandidateSplitSuggestionCompiler,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_repair_service import (
    AICandidateSuggestionRepairService,
)
from semantic_dsl_lab.services.effective_profile_service import EffectiveProfileService


def run_ai_candidate_review_command(args: object) -> None:
    review_input_path = Path(_required_arg(args, "review_input_file", "run-ai-candidate-review"))
    prompt_path = Path(_required_arg(args, "prompt_file", "run-ai-candidate-review"))
    output_dir = Path(_required_arg(args, "output_dir", "run-ai-candidate-review"))
    review_inputs = _load_review_inputs(review_input_path)
    review_inputs = _filter_review_inputs_by_queue(
        review_inputs,
        queue=getattr(args, "queue", None),
        exclude_queues=list(getattr(args, "exclude_queue", []) or []),
        include_split_llm=bool(getattr(args, "include_split_llm", False)),
        include_manual_llm=bool(getattr(args, "include_manual_llm", False)),
    )
    max_inputs = getattr(args, "max_inputs", None)
    if max_inputs is not None:
        review_inputs = review_inputs[:max_inputs]

    prompt_template = prompt_path.read_text(encoding="utf-8")
    backend_name = getattr(args, "backend", "mock")
    backend: AICandidateLLMBackend
    if backend_name == "mock":
        backend = MockAICandidateLLMBackend()
    elif backend_name == "ollama":
        model = _required_arg(args, "model", "run-ai-candidate-review")
        backend = OllamaAICandidateLLMBackend(
            model=model,
            url=getattr(args, "ollama_url", "http://localhost:11434/api/generate"),
            timeout=int(getattr(args, "timeout", 120)),
        )
    else:
        raise SystemExit(f"unsupported backend: {backend_name}")

    profile_repository = ProfileRepository()
    document_profile_path = Path(
        _required_arg(args, "document_profile", "run-ai-candidate-review")
    )
    base_profile_path = Path(
        getattr(args, "base_profile", None)
        or RESOURCES_DIR / "profiles" / "base_profile.json"
    )
    base_profile = profile_repository.load_base(base_profile_path)
    effective_profile = EffectiveProfileService(profile_repository).resolve(
        base_profile=base_profile,
        profile_path=document_profile_path,
    )
    repair_service = AICandidateSuggestionRepairService(
        contextual_merge_blocklist=list(
            effective_profile.ai_candidate_review.contextual_merge_blocklist
        )
    )

    artifacts = AICandidateLLMRunner(
        backend=backend,
        repair_service=repair_service,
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
    validation_summary = _build_run_validation_summary(
        artifacts.summary,
        artifacts.validated_batches,
    )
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
    print(
        "- semantic_guard_applied_suggestions: "
        f"{artifacts.summary.get('semantic_guard_applied_suggestions', 0)}"
    )


def compile_split_suggestions_command(args: object) -> None:
    split_input_path = Path(_required_arg(args, "split_input_file", "compile-split-suggestions"))
    output_dir = Path(_required_arg(args, "output_dir", "compile-split-suggestions"))
    review_inputs = _load_review_inputs(split_input_path)
    review_inputs = [item for item in review_inputs if item.queue_type == "split"]
    max_inputs = getattr(args, "max_inputs", None)
    if max_inputs is not None:
        review_inputs = review_inputs[:max_inputs]
    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=review_inputs)
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_json(output_dir / "ai_split_suggestions.json", artifacts.compiled_payloads)
    _write_json(
        output_dir / "ai_split_suggestions_validated.json",
        [item.model_dump(mode="json") for item in artifacts.validated_batches],
    )
    _write_json(
        output_dir / "ai_context_review_items.json",
        [item.model_dump(mode="json") for item in artifacts.context_review_items],
    )
    _write_json(
        output_dir / "ai_suppressed_items.json",
        [item.model_dump(mode="json") for item in artifacts.suppressed_items],
    )
    _write_json(
        output_dir / "ai_product_conflict_items.json",
        [item.model_dump(mode="json") for item in artifacts.product_conflict_items],
    )
    _write_json(
        output_dir / "ai_manual_review_items.json",
        [item.model_dump(mode="json") for item in artifacts.manual_review_items],
    )
    _write_json(output_dir / "ai_review_queue_summary.json", artifacts.review_queue_summary)
    validation_summary = _build_split_validation_summary(artifacts.validated_batches)
    _write_json(
        output_dir / "ai_split_suggestion_validation_summary.json",
        validation_summary,
    )
    _write_json(output_dir / "ai_split_compile_summary.json", artifacts.summary)
    print("Split suggestion compile result:")
    print(f"- split_inputs: {artifacts.summary.get('split_inputs', 0)}")
    print(f"- compiled_batches: {artifacts.summary.get('compiled_batches', 0)}")
    print(
        "- concept_split_suggestions: "
        f"{artifacts.summary.get('concept_split_suggestions', 0)}"
    )
    print(
        "- needs_human_review_suggestions: "
        f"{artifacts.summary.get('needs_human_review_suggestions', 0)}"
    )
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


def _required_arg(args: object, name: str, command: str) -> str:
    value = getattr(args, name, None)
    if value is None:
        raise SystemExit(f"--{name.replace('_', '-')} is required for {command}")
    return str(value)


def _load_review_inputs(path: Path) -> list[AICandidateReviewInput]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [AICandidateReviewInput.model_validate(item) for item in data]


def _filter_review_inputs_by_queue(
    review_inputs: list[AICandidateReviewInput],
    *,
    queue: str | None,
    exclude_queues: list[str],
    include_split_llm: bool,
    include_manual_llm: bool,
) -> list[AICandidateReviewInput]:
    selected_queue = queue or "default"
    if selected_queue == "all":
        allowed = {"merge"}
        if include_split_llm:
            allowed.add("split")
        if include_manual_llm:
            allowed.add("manual")
    elif selected_queue == "default":
        allowed = {"merge"}
        if include_split_llm:
            allowed.add("split")
    elif selected_queue == "manual":
        allowed = {"manual"} if include_manual_llm else set()
    elif selected_queue == "split" and not include_split_llm:
        allowed = set()
    elif selected_queue == "context":
        allowed = set()
    else:
        allowed = {selected_queue}
    allowed -= set(exclude_queues)
    return [
        item
        for item in review_inputs
        if (item.queue_type or "merge") in allowed
    ]


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _build_run_validation_summary(
    summary: dict[str, object],
    validated_batches: Sequence[AICandidateSuggestionBatch],
) -> dict[str, object]:
    return {
        "batches": len(validated_batches),
        "valid_batches": sum(
            1 for item in validated_batches if getattr(item, "status", None) == "valid"
        ),
        "partial_batches": sum(
            1 for item in validated_batches if getattr(item, "status", None) == "partial"
        ),
        "invalid_batches": sum(
            1 for item in validated_batches if getattr(item, "status", None) == "invalid"
        ),
        "accepted_suggestions": sum(
            len(getattr(item, "suggestions", [])) for item in validated_batches
        ),
        "invalid_items": sum(
            len(getattr(item, "invalid_items", [])) for item in validated_batches
        ),
        "empty_suggestion_batches": sum(
            1
            for item in validated_batches
            if any(
                invalid_item.get("kind") == "empty_suggestions"
                for invalid_item in getattr(item, "invalid_items", [])
            )
        ),
        "semantic_guard_applied_suggestions": summary.get(
            "semantic_guard_applied_suggestions",
            0,
        ),
        "alias_to_split_rewrites": summary.get("alias_to_split_rewrites", 0),
        "group_to_split_rewrites": summary.get("group_to_split_rewrites", 0),
        "risky_merge_rewrites": summary.get("risky_merge_rewrites", 0),
        "context_merge_rewrites": summary.get("context_merge_rewrites", 0),
        "representative_rewrites": summary.get("representative_rewrites", 0),
        "raw_notes_preserved": summary.get("raw_notes_preserved", 0),
        "machine_notes_generated": summary.get("machine_notes_generated", 0),
        "note_rewrites": summary.get("note_rewrites", 0),
        "note_consistency_warnings": summary.get("note_consistency_warnings", 0),
        "verb_like_entity_warnings": summary.get("verb_like_entity_warnings", 0),
    }
def _build_split_validation_summary(
    validated_batches: Sequence[AICandidateSuggestionBatch],
) -> dict[str, int]:
    return {
        "batches": len(validated_batches),
        "valid_batches": sum(1 for item in validated_batches if item.status == "valid"),
        "partial_batches": sum(1 for item in validated_batches if item.status == "partial"),
        "invalid_batches": sum(1 for item in validated_batches if item.status == "invalid"),
        "accepted_suggestions": sum(len(item.suggestions) for item in validated_batches),
        "invalid_items": sum(len(item.invalid_items) for item in validated_batches),
        "empty_suggestion_batches": sum(
            1
            for item in validated_batches
            if any(
                invalid_item.get("kind") == "empty_suggestions"
                for invalid_item in item.invalid_items
            )
        ),
    }
