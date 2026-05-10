import json
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.bootstrap import (
    AICandidateLLMRunArtifacts,
    AICandidateManualReviewItem,
    AICandidateReviewBuildResult,
    AICandidateReviewInput,
    AICandidateReviewSkippedItem,
    AICandidateSuggestion,
    AICandidateSuggestionBatch,
)
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.ai_candidate_llm_runner import (
    AICandidateLLMBackend,
    AICandidateLLMRunner,
    MockAICandidateLLMBackend,
    OllamaAICandidateLLMBackend,
)
from semantic_dsl_lab.services.ai_candidate_review_input_builder import (
    AICandidateReviewInputBuilder,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_repair_service import (
    AICandidateSuggestionRepairService,
)
from semantic_dsl_lab.services.effective_profile_service import EffectiveProfileService

ReviewQueue = Literal["default", "merge", "split", "all"]


class AICandidateReviewEvalService:
    """AI candidate review の再現可能な評価フローをまとめる。"""

    def __init__(
        self,
        *,
        bootstrap_pipeline: ResourceBootstrapPipeline | None = None,
        profile_repository: ProfileRepository | None = None,
    ) -> None:
        self.bootstrap_pipeline = bootstrap_pipeline or ResourceBootstrapPipeline()
        self.profile_repository = profile_repository or ProfileRepository()
        self.effective_profile_service = EffectiveProfileService(self.profile_repository)

    def run(
        self,
        *,
        source_path: Path,
        output_dir: Path,
        queue: ReviewQueue = "split",
        backend_name: Literal["mock", "ollama"] = "ollama",
        model: str = "qwen3.5:4b",
        prompt_path: Path | None = None,
        document_profile_path: Path | None = None,
        base_profile_path: Path | None = None,
        concepts_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        concept_seed_path: Path | None = None,
        max_candidates_per_input: int = 10,
        max_retries: int = 1,
        ollama_url: str = "http://localhost:11434/api/generate",
        timeout: int = 120,
    ) -> dict[str, object]:
        source_text = source_path.read_text(encoding="utf-8")
        prompt_path = prompt_path or Path("prompts/ai_candidate_review_prompt.md")
        document_profile_path = (
            document_profile_path
            or RESOURCES_DIR / "profiles" / "domains" / "default_domain_profile.json"
        )
        base_profile_path = base_profile_path or RESOURCES_DIR / "profiles" / "base_profile.json"
        concepts_path = concepts_path or RESOURCES_DIR / "concepts" / "default_concepts.json"
        results_path = results_path or RESOURCES_DIR / "results" / "default_results.json"
        templates_path = templates_path or RESOURCES_DIR / "templates" / "default_templates.json"

        bootstrap_dir = output_dir / "bootstrap"
        review_dir = output_dir / "review"
        run_dir = output_dir / "run"
        output_dir.mkdir(parents=True, exist_ok=True)

        bootstrap_result = self.bootstrap_pipeline.bootstrap(
            source_ref=str(source_path),
            source_text=source_text,
            base_profile_path=base_profile_path,
            document_profile_path=document_profile_path,
            concepts_path=concepts_path,
            results_path=results_path,
            templates_path=templates_path,
            concept_seed_path=concept_seed_path,
            output_dir=bootstrap_dir,
        )

        base_profile = self.profile_repository.load_base(base_profile_path)
        effective_profile = self.effective_profile_service.resolve(
            base_profile=base_profile,
            profile_path=document_profile_path,
        )
        review_artifacts = AICandidateReviewInputBuilder(
            max_candidates_per_input=max_candidates_per_input,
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
            concept_candidates=bootstrap_result.concept_candidates,
            review_items=bootstrap_result.review_items,
            similarities=bootstrap_result.candidate_similarities,
            similarity_groups=bootstrap_result.candidate_similarity_groups,
        )
        self._write_review_outputs(review_dir, review_artifacts)
        review_inputs = self._select_review_inputs(review_artifacts, queue=queue)

        prompt_template = prompt_path.read_text(encoding="utf-8")
        repair_service = AICandidateSuggestionRepairService(
            contextual_merge_blocklist=list(
                effective_profile.ai_candidate_review.contextual_merge_blocklist
            )
        )
        backend = self._build_backend(
            backend_name=backend_name,
            model=model,
            ollama_url=ollama_url,
            timeout=timeout,
        )
        run_artifacts = AICandidateLLMRunner(
            backend=backend,
            repair_service=repair_service,
            max_retries=max_retries,
        ).run(
            review_inputs=review_inputs,
            prompt_template=prompt_template,
        )
        self._write_run_outputs(run_dir, run_artifacts)

        evaluation_summary = build_ai_candidate_review_evaluation_summary(
            review_inputs=review_inputs,
            validated_batches=run_artifacts.validated_batches,
            queue=queue,
            backend=run_artifacts.summary.get("backend"),
            model=run_artifacts.summary.get("model"),
            source_path=source_path,
            output_dir=output_dir,
            review_summary=review_artifacts.ai_review_queue_summary,
            run_summary=run_artifacts.summary,
        )
        (output_dir / "evaluation_summary.json").write_text(
            json.dumps(evaluation_summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return evaluation_summary

    def _build_backend(
        self,
        *,
        backend_name: Literal["mock", "ollama"],
        model: str,
        ollama_url: str,
        timeout: int,
    ) -> AICandidateLLMBackend:
        if backend_name == "mock":
            return MockAICandidateLLMBackend()
        return OllamaAICandidateLLMBackend(
            model=model,
            url=ollama_url,
            timeout=timeout,
        )

    def _select_review_inputs(
        self,
        review_artifacts: AICandidateReviewBuildResult,
        *,
        queue: ReviewQueue,
    ) -> list[AICandidateReviewInput]:
        if queue == "default":
            return list(review_artifacts.ai_review_inputs)
        if queue == "merge":
            return list(review_artifacts.ai_merge_review_inputs)
        if queue == "split":
            return list(review_artifacts.ai_split_review_inputs)
        return list(review_artifacts.ai_review_inputs)

    def _write_review_outputs(
        self,
        output_dir: Path,
        review_artifacts: AICandidateReviewBuildResult,
    ) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        payloads: dict[str, Sequence[BaseModel]] = {
            "ai_review_inputs.json": review_artifacts.ai_review_inputs,
            "ai_merge_review_inputs.json": review_artifacts.ai_merge_review_inputs,
            "ai_split_review_inputs.json": review_artifacts.ai_split_review_inputs,
            "ai_context_review_items.json": review_artifacts.ai_context_review_items,
            "ai_singleton_candidate_items.json": review_artifacts.ai_singleton_candidate_items,
            "ai_suppressed_items.json": review_artifacts.ai_suppressed_items,
            "ai_manual_review_items.json": review_artifacts.ai_manual_review_items,
            "ai_review_input_skipped.json": review_artifacts.ai_review_input_skipped,
        }
        for filename, items in payloads.items():
            (output_dir / filename).write_text(
                json.dumps(
                    [item.model_dump(mode="json") for item in items],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        (output_dir / "ai_review_queue_summary.json").write_text(
            json.dumps(
                review_artifacts.ai_review_queue_summary,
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
        (output_dir / "ai_review_input_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _write_run_outputs(
        self,
        output_dir: Path,
        run_artifacts: AICandidateLLMRunArtifacts,
    ) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "ai_llm_raw_responses.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in run_artifacts.raw_responses],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (output_dir / "ai_suggestions_repaired.json").write_text(
            json.dumps(run_artifacts.repaired_payloads, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (output_dir / "ai_suggestions_validated.json").write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in run_artifacts.validated_batches],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        validation_summary = _build_validation_summary(run_artifacts)
        (output_dir / "ai_suggestion_validation_summary.json").write_text(
            json.dumps(validation_summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (output_dir / "ai_llm_run_summary.json").write_text(
            json.dumps(run_artifacts.summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def build_ai_candidate_review_evaluation_summary(
    *,
    review_inputs: list[AICandidateReviewInput],
    validated_batches: list[AICandidateSuggestionBatch],
    queue: ReviewQueue,
    backend: object,
    model: object,
    source_path: Path,
    output_dir: Path,
    review_summary: Mapping[str, object],
    run_summary: Mapping[str, object],
) -> dict[str, object]:
    review_input_by_id = {item.input_id: item for item in review_inputs}
    batch_results: list[dict[str, object]] = []
    usable_batches = 0
    for batch in validated_batches:
        review_input = review_input_by_id.get(batch.input_id)
        suggestions = list(batch.suggestions)
        usable_reasons = [
            _usable_reason(suggestion)
            for suggestion in suggestions
            if _usable_reason(suggestion) is not None
        ]
        usable = bool(usable_reasons)
        if usable:
            usable_batches += 1
        batch_results.append(
            {
                "input_id": batch.input_id,
                "group_id": batch.group_id,
                "status": batch.status,
                "queue_type": review_input.queue_type if review_input is not None else None,
                "candidate_surfaces": (
                    [candidate.surface for candidate in review_input.candidates]
                    if review_input is not None
                    else []
                ),
                "suggestion_types": [suggestion.suggestion_type for suggestion in suggestions],
                "usable_without_edit": usable,
                "usable_reasons": usable_reasons,
                "invalid_item_kinds": [
                    str(item.get("kind"))
                    for item in batch.invalid_items
                    if item.get("kind") is not None
                ],
            }
        )
    total_batches = len(validated_batches)
    manual_needed_batches = total_batches - usable_batches
    usable_rate = (usable_batches / total_batches) if total_batches else 0.0
    manual_needed_rate = (manual_needed_batches / total_batches) if total_batches else 0.0
    return {
        "source_path": str(source_path),
        "output_dir": str(output_dir),
        "queue": queue,
        "backend": backend,
        "model": model,
        "inputs_requested": len(review_inputs),
        "validated_batches": total_batches,
        "usable_batches": usable_batches,
        "manual_needed_batches": manual_needed_batches,
        "usable_rate": usable_rate,
        "manual_needed_rate": manual_needed_rate,
        "review_queue_summary": dict(review_summary),
        "run_summary": dict(run_summary),
        "batch_results": batch_results,
    }


def _usable_reason(suggestion: AICandidateSuggestion) -> str | None:
    if suggestion.suggestion_type == "concept_split":
        return "concept_split"
    if suggestion.separate_candidate_ids:
        return "separate_candidate_ids"
    if (
        suggestion.suggestion_type in {"concept_group", "concept_alias"}
        and len(suggestion.source_candidate_ids) > 1
    ):
        return "group_multi_source"
    return None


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
) -> dict[str, int | dict[str, int]]:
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


def _build_validation_summary(
    run_artifacts: AICandidateLLMRunArtifacts,
) -> dict[str, int]:
    return {
        "batches": len(run_artifacts.validated_batches),
        "valid_batches": sum(
            1 for item in run_artifacts.validated_batches if item.status == "valid"
        ),
        "partial_batches": sum(
            1 for item in run_artifacts.validated_batches if item.status == "partial"
        ),
        "invalid_batches": sum(
            1 for item in run_artifacts.validated_batches if item.status == "invalid"
        ),
        "accepted_suggestions": sum(
            len(item.suggestions) for item in run_artifacts.validated_batches
        ),
        "invalid_items": sum(
            len(item.invalid_items) for item in run_artifacts.validated_batches
        ),
        "empty_suggestion_batches": sum(
            1
            for item in run_artifacts.validated_batches
            if any(
                invalid_item.get("kind") == "empty_suggestions"
                for invalid_item in item.invalid_items
            )
        ),
        "semantic_guard_applied_suggestions": run_artifacts.summary.get(
            "semantic_guard_applied_suggestions",
            0,
        ),
        "alias_to_split_rewrites": run_artifacts.summary.get("alias_to_split_rewrites", 0),
        "group_to_split_rewrites": run_artifacts.summary.get("group_to_split_rewrites", 0),
        "risky_merge_rewrites": run_artifacts.summary.get("risky_merge_rewrites", 0),
        "context_merge_rewrites": run_artifacts.summary.get("context_merge_rewrites", 0),
        "representative_rewrites": run_artifacts.summary.get(
            "representative_rewrites",
            0,
        ),
        "raw_notes_preserved": run_artifacts.summary.get("raw_notes_preserved", 0),
        "machine_notes_generated": run_artifacts.summary.get(
            "machine_notes_generated",
            0,
        ),
        "note_rewrites": run_artifacts.summary.get("note_rewrites", 0),
        "note_consistency_warnings": run_artifacts.summary.get(
            "note_consistency_warnings",
            0,
        ),
        "verb_like_entity_warnings": run_artifacts.summary.get(
            "verb_like_entity_warnings",
            0,
        ),
    }
