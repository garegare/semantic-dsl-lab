import hashlib
import json
from datetime import UTC, datetime
from typing import Protocol
from urllib import error, request

from semantic_dsl_lab.models.bootstrap import (
    AICandidateLLMRawResponse,
    AICandidateLLMRunArtifacts,
    AICandidateReviewInput,
    AICandidateSuggestionBatch,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_repair_service import (
    AICandidateSuggestionRepairService,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_validator import (
    AICandidateSuggestionValidator,
)


class AICandidateLLMBackend(Protocol):
    def generate(
        self,
        prompt: str,
        *,
        review_input: AICandidateReviewInput,
        prompt_hash: str,
    ) -> AICandidateLLMRawResponse: ...


class MockAICandidateLLMBackend:
    """固定 JSON を返すテスト用 backend。"""

    backend_name = "mock"
    model_name = "mock-fixed"

    def generate(
        self,
        prompt: str,
        *,
        review_input: AICandidateReviewInput,
        prompt_hash: str,
    ) -> AICandidateLLMRawResponse:
        del prompt
        representative_candidate_id = (
            review_input.candidates[0].candidate_id if review_input.candidates else "CC-MOCK-001"
        )
        merge_candidate_ids = [
            candidate.candidate_id for candidate in review_input.candidates[1:2]
        ]
        payload = {
            "decisions": [
                {
                    "suggestion_type": "concept_group",
                    "representative_candidate_id": representative_candidate_id,
                    "merge_candidate_ids": merge_candidate_ids,
                    "separate_candidate_ids": [],
                    "review_notes": ["mock backend が生成した draft decision"],
                    "confidence": 0.5,
                }
            ],
        }
        return AICandidateLLMRawResponse(
            backend=self.backend_name,
            model=self.model_name,
            input_id=review_input.input_id,
            group_id=review_input.group_id,
            prompt_hash=prompt_hash,
            raw_text=json.dumps(payload, ensure_ascii=False, indent=2),
            raw_json=payload,
            created_at=_utcnow(),
            status="ok",
        )


class OllamaAICandidateLLMBackend:
    """Ollama local API backend。"""

    backend_name = "ollama"

    def __init__(
        self,
        *,
        model: str,
        url: str = "http://localhost:11434/api/generate",
        timeout: int = 120,
    ) -> None:
        self.model = model
        self.url = url
        self.timeout = timeout

    def generate(
        self,
        prompt: str,
        *,
        review_input: AICandidateReviewInput,
        prompt_hash: str,
    ) -> AICandidateLLMRawResponse:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "think": False,
        }
        created_at = _utcnow()
        try:
            http_request = request.Request(
                self.url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(http_request, timeout=self.timeout) as response:
                response_text = response.read().decode("utf-8")
        except (error.URLError, TimeoutError, OSError, ValueError) as exc:
            return AICandidateLLMRawResponse(
                backend=self.backend_name,
                model=self.model,
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash=prompt_hash,
                raw_text="",
                raw_json=None,
                created_at=created_at,
                status="error",
                error_message=str(exc),
            )

        try:
            parsed = json.loads(response_text)
        except json.JSONDecodeError as exc:
            return AICandidateLLMRawResponse(
                backend=self.backend_name,
                model=self.model,
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash=prompt_hash,
                raw_text=response_text,
                raw_json=None,
                created_at=created_at,
                status="error",
                error_message=f"invalid_ollama_json: {exc}",
            )

        if not isinstance(parsed, dict):
            return AICandidateLLMRawResponse(
                backend=self.backend_name,
                model=self.model,
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash=prompt_hash,
                raw_text=response_text,
                raw_json=parsed if isinstance(parsed, list) else None,
                created_at=created_at,
                status="error",
                error_message="ollama_response_must_be_object",
            )

        llm_text = parsed.get("response")
        if not isinstance(llm_text, str):
            return AICandidateLLMRawResponse(
                backend=self.backend_name,
                model=self.model,
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash=prompt_hash,
                raw_text=response_text,
                raw_json=parsed,
                created_at=created_at,
                status="error",
                error_message="ollama_response_missing_text",
            )

        return AICandidateLLMRawResponse(
            backend=self.backend_name,
            model=self.model,
            input_id=review_input.input_id,
            group_id=review_input.group_id,
            prompt_hash=prompt_hash,
            raw_text=llm_text,
            raw_json=parsed,
            created_at=created_at,
            status="ok",
        )


class AICandidateLLMRunner:
    """review input 群を backend に流し、repair / validate まで行う。"""

    def __init__(
        self,
        *,
        backend: AICandidateLLMBackend,
        repair_service: AICandidateSuggestionRepairService | None = None,
        validator: AICandidateSuggestionValidator | None = None,
        max_retries: int = 1,
    ) -> None:
        self.backend = backend
        self.repair_service = repair_service or AICandidateSuggestionRepairService()
        self.validator = validator or AICandidateSuggestionValidator()
        self.max_retries = max(0, max_retries)

    def run(
        self,
        *,
        review_inputs: list[AICandidateReviewInput],
        prompt_template: str,
    ) -> AICandidateLLMRunArtifacts:
        raw_responses: list[AICandidateLLMRawResponse] = []
        repaired_payloads: list[dict[str, object]] = []
        validated_batches = []
        retries_attempted = 0
        retry_recovered_batches = 0
        for review_input in review_inputs:
            prompt = self.render_prompt(prompt_template, review_input=review_input)
            prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            (
                input_raw_responses,
                repaired_payload,
                validated_batch,
                input_retries_attempted,
                retry_recovered,
            ) = self._run_single_input(
                review_input=review_input,
                prompt=prompt,
                prompt_hash=prompt_hash,
            )
            raw_responses.extend(input_raw_responses)
            repaired_payloads.append(repaired_payload)
            validated_batches.append(validated_batch)
            retries_attempted += input_retries_attempted
            retry_recovered_batches += 1 if retry_recovered else 0
        empty_suggestion_batches = sum(
            1
            for item in validated_batches
            if any(
                invalid_item.get("kind") == "empty_suggestions"
                for invalid_item in item.invalid_items
            )
        )
        guard_counts = self._guard_summary(repaired_payloads)
        summary = {
            "inputs_requested": len(review_inputs),
            "raw_responses": len(raw_responses),
            "repair_success": len(repaired_payloads),
            "validation_valid_batches": sum(
                1 for item in validated_batches if item.status == "valid"
            ),
            "validation_partial_batches": sum(
                1 for item in validated_batches if item.status == "partial"
            ),
            "validation_invalid_batches": sum(
                1 for item in validated_batches if item.status == "invalid"
            ),
            "empty_suggestion_batches": empty_suggestion_batches,
            "needs_manual_review_batches": sum(
                1
                for item in validated_batches
                if item.status in {"partial", "invalid"}
            ),
            "retries_attempted": retries_attempted,
            "retry_recovered_batches": retry_recovered_batches,
            "backend": raw_responses[0].backend if raw_responses else None,
            "model": raw_responses[0].model if raw_responses else None,
            "raw_error_responses": sum(1 for item in raw_responses if item.status == "error"),
            **guard_counts,
        }
        return AICandidateLLMRunArtifacts(
            raw_responses=raw_responses,
            repaired_payloads=repaired_payloads,
            validated_batches=validated_batches,
            summary=summary,
        )

    def render_prompt(
        self,
        prompt_template: str,
        *,
        review_input: AICandidateReviewInput,
    ) -> str:
        input_json = json.dumps(
            review_input.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
        if "{{INPUT_JSON}}" in prompt_template:
            return prompt_template.replace("{{INPUT_JSON}}", input_json)
        return prompt_template.rstrip() + "\n\n" + input_json + "\n"

    def _run_single_input(
        self,
        *,
        review_input: AICandidateReviewInput,
        prompt: str,
        prompt_hash: str,
    ) -> tuple[
        list[AICandidateLLMRawResponse],
        dict[str, object],
        AICandidateSuggestionBatch,
        int,
        bool,
    ]:
        raw_responses: list[AICandidateLLMRawResponse] = []
        first_retry_reason: str | None = None
        initial_status: str | None = None
        retries_attempted = 0
        for attempt in range(1, self.max_retries + 2):
            raw_response = self.backend.generate(
                prompt,
                review_input=review_input,
                prompt_hash=prompt_hash,
            )
            raw_response.attempt = attempt
            if attempt > 1:
                raw_response.retry_triggered_by = first_retry_reason
            raw_responses.append(raw_response)
            repaired_payload = self.repair_service.repair(raw_response, review_input=review_input)
            repaired_payload["retry_attempted"] = attempt > 1 or retries_attempted > 0
            validated_batch = self.validator.validate_payload(
                repaired_payload,
                review_inputs=[review_input],
            )[0]
            batch_retry_reason = self._retry_reason(raw_response, validated_batch)
            if attempt == 1:
                initial_status = validated_batch.status
            if batch_retry_reason is None or attempt > self.max_retries:
                retry_recovered = (
                    retries_attempted > 0
                    and initial_status in {"partial", "invalid"}
                    and validated_batch.status == "valid"
                )
                return (
                    raw_responses,
                    repaired_payload,
                    validated_batch,
                    retries_attempted,
                    retry_recovered,
                )
            retries_attempted += 1
            first_retry_reason = batch_retry_reason

        raise AssertionError("unreachable")

    def _retry_reason(
        self,
        raw_response: AICandidateLLMRawResponse,
        validated_batch: AICandidateSuggestionBatch,
    ) -> str | None:
        if raw_response.status == "error":
            return "backend_error"
        invalid_items = validated_batch.invalid_items
        if any(item.get("kind") == "empty_suggestions" for item in invalid_items):
            return "empty_suggestions"
        return None

    def _guard_summary(
        self,
        repaired_payloads: list[dict[str, object]],
    ) -> dict[str, int]:
        counters = {
            "semantic_guard_applied_suggestions": 0,
            "alias_to_split_rewrites": 0,
            "group_to_split_rewrites": 0,
            "risky_merge_rewrites": 0,
            "context_merge_rewrites": 0,
            "representative_rewrites": 0,
            "raw_notes_preserved": 0,
            "machine_notes_generated": 0,
            "note_rewrites": 0,
            "note_consistency_warnings": 0,
            "verb_like_entity_warnings": 0,
        }
        for payload in repaired_payloads:
            suggestions = payload.get("suggestions")
            if not isinstance(suggestions, list):
                continue
            for suggestion in suggestions:
                if not isinstance(suggestion, dict):
                    continue
                flags = suggestion.get("_semantic_guard_flags")
                if not isinstance(flags, list) or not flags:
                    continue
                if any(flag != "machine_notes_generated" for flag in flags):
                    counters["semantic_guard_applied_suggestions"] += 1
                for flag in flags:
                    if flag in counters:
                        counters[flag] += 1
        return counters


def _utcnow() -> str:
    return datetime.now(UTC).isoformat()
