import json
from typing import Any, Literal

from pydantic import ValidationError

from semantic_dsl_lab.models.bootstrap import (
    AICandidateReviewInput,
    AICandidateSuggestion,
    AICandidateSuggestionBatch,
)


class AICandidateSuggestionValidator:
    """LLM が返した AI整理案 JSON を検証する。"""

    EMPTY_SUGGESTIONS_MESSAGE = (
        "LLM output produced no suggestions after repair; send input to human review."
    )

    def validate_json(
        self,
        payload: str,
        *,
        review_inputs: list[AICandidateReviewInput],
    ) -> list[AICandidateSuggestionBatch]:
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError as exc:
            return [
                AICandidateSuggestionBatch(
                    batch_id="INVALID-BATCH-001",
                    input_id="",
                    suggestions=[],
                    invalid_items=[
                        {
                            "kind": "invalid_json",
                            "message": str(exc),
                        }
                    ],
                    status="invalid",
                )
            ]
        return self.validate_payload(parsed, review_inputs=review_inputs)

    def validate_payload(
        self,
        payload: Any,
        *,
        review_inputs: list[AICandidateReviewInput],
    ) -> list[AICandidateSuggestionBatch]:
        batch_payloads = payload if isinstance(payload, list) else [payload]
        candidate_ids_by_input_id = {
            review_input.input_id: {
                candidate.candidate_id for candidate in review_input.candidates
            }
            for review_input in review_inputs
        }
        results: list[AICandidateSuggestionBatch] = []
        for index, batch_payload in enumerate(batch_payloads, start=1):
            results.append(
                self._validate_batch(
                    batch_payload=batch_payload,
                    batch_index=index,
                    candidate_ids_by_input_id=candidate_ids_by_input_id,
                )
            )
        return results

    def _validate_batch(
        self,
        *,
        batch_payload: Any,
        batch_index: int,
        candidate_ids_by_input_id: dict[str, set[str]],
    ) -> AICandidateSuggestionBatch:
        if not isinstance(batch_payload, dict):
            return AICandidateSuggestionBatch(
                batch_id=f"INVALID-BATCH-{batch_index:03d}",
                input_id="",
                suggestions=[],
                invalid_items=[
                    {
                        "kind": "invalid_batch",
                        "message": "Batch payload must be an object.",
                        "payload": batch_payload,
                    }
                ],
                status="invalid",
            )

        batch_id = str(batch_payload.get("batch_id") or f"AISB-{batch_index:03d}")
        input_id = str(batch_payload.get("input_id") or "")
        group_id = batch_payload.get("group_id")
        allowed_candidate_ids = candidate_ids_by_input_id.get(input_id, set())
        invalid_items: list[dict[str, Any]] = []
        suggestions: list[AICandidateSuggestion] = []
        raw_suggestions = batch_payload.get("suggestions", [])
        if not isinstance(raw_suggestions, list):
            invalid_items.append(
                {
                    "kind": "invalid_suggestions",
                    "message": "suggestions must be a list.",
                }
            )
            raw_suggestions = []
        raw_suggestions_empty = len(raw_suggestions) == 0
        if input_id not in candidate_ids_by_input_id:
            invalid_items.append(
                {
                    "kind": "unknown_input_id",
                    "input_id": input_id,
                }
            )

        for suggestion_index, suggestion_payload in enumerate(raw_suggestions, start=1):
            if not isinstance(suggestion_payload, dict):
                invalid_items.append(
                    {
                        "kind": "invalid_suggestion",
                        "index": suggestion_index,
                        "payload": suggestion_payload,
                    }
                )
                continue
            try:
                suggestion = AICandidateSuggestion.model_validate(suggestion_payload)
            except ValidationError as exc:
                invalid_items.append(
                    {
                        "kind": "schema_error",
                        "index": suggestion_index,
                        "errors": exc.errors(),
                        "payload": suggestion_payload,
                    }
                )
                continue
            representative_concept_id = suggestion.representative_concept_id.strip()
            if not representative_concept_id:
                invalid_items.append(
                    {
                        "kind": "empty_representative_concept_id",
                        "index": suggestion_index,
                        "suggestion_id": suggestion.suggestion_id,
                    }
                )
                continue
            unknown_source_ids = sorted(
                candidate_id
                for candidate_id in suggestion.source_candidate_ids
                if candidate_id not in allowed_candidate_ids
            )
            if unknown_source_ids:
                invalid_items.append(
                    {
                        "kind": "unknown_source_candidate_ids",
                        "index": suggestion_index,
                        "suggestion_id": suggestion.suggestion_id,
                        "candidate_ids": unknown_source_ids,
                    }
                )
                continue
            suggestion.representative_concept_id = representative_concept_id
            if suggestion.status == "approved":
                invalid_items.append(
                    {
                        "kind": "approved_status_normalized",
                        "index": suggestion_index,
                        "suggestion_id": suggestion.suggestion_id,
                    }
                )
                suggestion.status = "needs_review"
            suggestions.append(suggestion)

        if raw_suggestions_empty:
            invalid_items.append(
                {
                    "kind": "empty_suggestions",
                    "reason_code": "empty_suggestions",
                    "retry_attempted": bool(batch_payload.get("retry_attempted", False)),
                    "retry_recovered": False,
                    "recommended_action": "manual_review_input",
                    "message": self.EMPTY_SUGGESTIONS_MESSAGE,
                }
            )

        status: Literal["valid", "partial", "invalid"] = "valid"
        if any(item.get("kind") == "empty_suggestions" for item in invalid_items):
            status = "partial"
        elif invalid_items and suggestions:
            status = "partial"
        elif invalid_items and not suggestions:
            status = "invalid"
        return AICandidateSuggestionBatch(
            batch_id=batch_id,
            input_id=input_id,
            group_id=str(group_id) if group_id is not None else None,
            suggestions=suggestions,
            invalid_items=invalid_items,
            status=status,
        )
