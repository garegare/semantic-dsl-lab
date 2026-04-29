import hashlib
import json
from datetime import UTC, datetime
from typing import Protocol
from urllib import error, request

from semantic_dsl_lab.models.bootstrap import (
    AICandidateLLMRawResponse,
    AICandidateLLMRunArtifacts,
    AICandidateReviewInput,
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
        source_candidate_ids = [
            candidate.candidate_id for candidate in review_input.candidates[:2]
        ]
        canonical_name = (
            review_input.candidates[0].surface
            if review_input.candidates
            else "mock candidate group"
        )
        representative_concept_id = (
            review_input.candidates[0].suggested_concept_id
            if review_input.candidates and review_input.candidates[0].suggested_concept_id
            else f"C_AUTO_{review_input.input_id}"
        )
        candidate_type = (
            review_input.candidates[0].suggested_type
            if review_input.candidates and review_input.candidates[0].suggested_type
            else "entity"
        )
        payload = {
            "batch_id": f"AISB-{review_input.input_id}",
            "input_id": review_input.input_id,
            "group_id": review_input.group_id,
            "suggestions": [
                {
                    "suggestion_id": f"{review_input.input_id}-S001",
                    "suggestion_type": "concept_group",
                    "representative_concept_id": representative_concept_id,
                    "canonical_name": canonical_name,
                    "type": candidate_type,
                    "aliases": [],
                    "source_candidate_ids": source_candidate_ids,
                    "merge_candidate_ids": [],
                    "merge_candidates": [],
                    "separate_candidate_ids": [],
                    "separate_candidates": [],
                    "review_notes": ["mock backend が生成した draft suggestion"],
                    "evidence": ["mock backend"],
                    "confidence": 0.5,
                    "status": "needs_review",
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
    ) -> None:
        self.backend = backend
        self.repair_service = repair_service or AICandidateSuggestionRepairService()
        self.validator = validator or AICandidateSuggestionValidator()

    def run(
        self,
        *,
        review_inputs: list[AICandidateReviewInput],
        prompt_template: str,
    ) -> AICandidateLLMRunArtifacts:
        raw_responses: list[AICandidateLLMRawResponse] = []
        repaired_payloads: list[dict[str, object]] = []
        for review_input in review_inputs:
            prompt = self.render_prompt(prompt_template, review_input=review_input)
            prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            raw_response = self.backend.generate(
                prompt,
                review_input=review_input,
                prompt_hash=prompt_hash,
            )
            raw_responses.append(raw_response)
            repaired_payloads.append(
                self.repair_service.repair(raw_response, review_input=review_input)
            )

        validated_batches = self.validator.validate_payload(
            repaired_payloads,
            review_inputs=review_inputs,
        )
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
            "backend": raw_responses[0].backend if raw_responses else None,
            "model": raw_responses[0].model if raw_responses else None,
            "raw_error_responses": sum(1 for item in raw_responses if item.status == "error"),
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


def _utcnow() -> str:
    return datetime.now(UTC).isoformat()
