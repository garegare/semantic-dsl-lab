import json
from typing import Any

import pytest

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateLLMRawResponse,
    AICandidateReviewInput,
)
from semantic_dsl_lab.services.ai_candidate_llm_runner import (
    AICandidateLLMRunner,
    MockAICandidateLLMBackend,
    OllamaAICandidateLLMBackend,
)


def _review_input() -> AICandidateReviewInput:
    return AICandidateReviewInput(
        input_id="AIRI-001",
        group_id="CSG-001",
        task="task",
        candidates=[
            AICandidateInputCandidate(
                candidate_id="CC-001",
                surface="token",
                suggested_concept_id="C_TOKEN",
                suggested_type="entity",
            ),
            AICandidateInputCandidate(
                candidate_id="CC-002",
                surface="トークン",
                suggested_concept_id="C_TOKEN",
                suggested_type="entity",
            ),
        ],
    )


def _review_input_with_semantic_guard_case() -> AICandidateReviewInput:
    return AICandidateReviewInput(
        input_id="AIRI-SEM-001",
        group_id="CSG-SEM-001",
        task="task",
        candidates=[
            AICandidateInputCandidate(
                candidate_id="CC-001",
                surface="personal access token",
                suggested_concept_id="C_PERSONAL_ACCESS_TOKEN",
                suggested_type="entity",
                review_priority=10,
            ),
            AICandidateInputCandidate(
                candidate_id="CC-002",
                surface="access token",
                suggested_concept_id="C_ACCESS_TOKEN",
                suggested_type="entity",
                review_priority=7,
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-003",
                surface="token",
                suggested_concept_id="C_TOKEN_GENERIC",
                suggested_type="entity",
                review_priority=2,
                warnings=["weak_context_word"],
            ),
        ],
    )


def test_mock_runner_generates_validated_artifacts() -> None:
    runner = AICandidateLLMRunner(backend=MockAICandidateLLMBackend())

    artifacts = runner.run(
        review_inputs=[_review_input()],
        prompt_template="Prompt\n\n{{INPUT_JSON}}",
    )

    assert len(artifacts.raw_responses) == 1
    assert artifacts.raw_responses[0].backend == "mock"
    assert len(artifacts.repaired_payloads) == 1
    assert artifacts.validated_batches[0].status == "valid"
    assert (
        artifacts.validated_batches[0].suggestions[0].source_candidate_ids
        == ["CC-001", "CC-002"]
    )
    assert artifacts.summary["validation_valid_batches"] == 1


def test_runner_marks_empty_suggestion_batches_for_manual_review() -> None:
    class _EmptyDecisionBackend:
        def generate(
            self,
            prompt: str,
            *,
            review_input: AICandidateReviewInput,
            prompt_hash: str,
        ) -> AICandidateLLMRawResponse:
            del prompt, prompt_hash
            return AICandidateLLMRawResponse(
                backend="mock",
                model="mock-empty",
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash="hash",
                raw_text=json.dumps({"decisions": []}, ensure_ascii=False),
                created_at="2026-04-29T00:00:00+00:00",
                status="ok",
            )

    runner = AICandidateLLMRunner(backend=_EmptyDecisionBackend())
    artifacts = runner.run(
        review_inputs=[_review_input()],
        prompt_template="Prompt\n\n{{INPUT_JSON}}",
    )

    assert artifacts.validated_batches[0].status == "partial"
    assert artifacts.validated_batches[0].invalid_items[0]["reason_code"] == "empty_suggestions"
    assert artifacts.validated_batches[0].invalid_items[0]["retry_attempted"] is True
    assert artifacts.summary["validation_partial_batches"] == 1
    assert artifacts.summary["empty_suggestion_batches"] == 1
    assert artifacts.summary["needs_manual_review_batches"] == 1


def test_runner_retries_once_and_recovers_from_empty_suggestions() -> None:
    class _RetryThenRecoverBackend:
        def __init__(self) -> None:
            self.calls = 0

        def generate(
            self,
            prompt: str,
            *,
            review_input: AICandidateReviewInput,
            prompt_hash: str,
        ) -> AICandidateLLMRawResponse:
            del prompt, prompt_hash
            self.calls += 1
            raw_text = (
                json.dumps({"decisions": []}, ensure_ascii=False)
                if self.calls == 1
                else json.dumps(
                    {
                        "decisions": [
                            {
                                "suggestion_type": "concept_group",
                                "representative_candidate_id": "CC-001",
                                "merge_candidate_ids": ["CC-002"],
                                "separate_candidate_ids": [],
                                "review_notes": ["retry recovered"],
                                "confidence": 0.8,
                            }
                        ]
                    },
                    ensure_ascii=False,
                )
            )
            return AICandidateLLMRawResponse(
                backend="mock",
                model="mock-retry",
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash="hash",
                raw_text=raw_text,
                created_at="2026-04-29T00:00:00+00:00",
                status="ok",
            )

    backend = _RetryThenRecoverBackend()
    runner = AICandidateLLMRunner(backend=backend, max_retries=1)
    artifacts = runner.run(
        review_inputs=[_review_input()],
        prompt_template="Prompt\n\n{{INPUT_JSON}}",
    )

    assert backend.calls == 2
    assert len(artifacts.raw_responses) == 2
    assert artifacts.raw_responses[0].attempt == 1
    assert artifacts.raw_responses[1].attempt == 2
    assert artifacts.raw_responses[1].retry_triggered_by == "empty_suggestions"
    assert artifacts.validated_batches[0].status == "valid"
    assert artifacts.summary["retries_attempted"] == 1
    assert artifacts.summary["retry_recovered_batches"] == 1
    assert artifacts.summary["empty_suggestion_batches"] == 0


def test_runner_counts_semantic_guard_rewrites() -> None:
    class _GuardedDecisionBackend:
        def generate(
            self,
            prompt: str,
            *,
            review_input: AICandidateReviewInput,
            prompt_hash: str,
        ) -> AICandidateLLMRawResponse:
            del prompt, prompt_hash
            return AICandidateLLMRawResponse(
                backend="mock",
                model="mock-guard",
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash="hash",
                raw_text=json.dumps(
                    {
                        "decisions": [
                            {
                                "suggestion_type": "concept_alias",
                                "representative_candidate_id": "CC-001",
                                "merge_candidate_ids": ["CC-002"],
                                "separate_candidate_ids": ["CC-003"],
                                "review_notes": ["統合候補"],
                                "confidence": 0.8,
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                created_at="2026-04-29T00:00:00+00:00",
                status="ok",
            )

    runner = AICandidateLLMRunner(backend=_GuardedDecisionBackend())
    artifacts = runner.run(
        review_inputs=[_review_input_with_semantic_guard_case()],
        prompt_template="Prompt\n\n{{INPUT_JSON}}",
    )

    assert artifacts.validated_batches[0].status == "valid"
    assert artifacts.summary["semantic_guard_applied_suggestions"] == 1
    assert artifacts.summary["alias_to_split_rewrites"] == 1
    assert artifacts.summary["risky_merge_rewrites"] == 1
    assert artifacts.summary["note_consistency_warnings"] == 1
    assert artifacts.summary["raw_notes_preserved"] == 1
    assert artifacts.summary["machine_notes_generated"] == 1
    assert artifacts.summary["note_rewrites"] == 1


def test_runner_reports_context_merge_rewrite_in_summary() -> None:
    class _ContextMergeBackend:
        def generate(
            self,
            prompt: str,
            *,
            review_input: AICandidateReviewInput,
            prompt_hash: str,
        ) -> AICandidateLLMRawResponse:
            del prompt, prompt_hash
            return AICandidateLLMRawResponse(
                backend="mock",
                model="mock-context",
                input_id=review_input.input_id,
                group_id=review_input.group_id,
                prompt_hash="hash",
                raw_text=json.dumps(
                    {
                        "decisions": [
                            {
                                "suggestion_type": "concept_group",
                                "representative_candidate_id": "CC-001",
                                "merge_candidate_ids": ["CC-003"],
                                "separate_candidate_ids": [],
                                "review_notes": ["token を含める"],
                                "confidence": 0.8,
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                created_at="2026-04-29T00:00:00+00:00",
                status="ok",
            )

    runner = AICandidateLLMRunner(backend=_ContextMergeBackend())
    artifacts = runner.run(
        review_inputs=[_review_input_with_semantic_guard_case()],
        prompt_template="Prompt\n\n{{INPUT_JSON}}",
    )

    assert artifacts.summary["context_merge_rewrites"] == 1


def test_render_prompt_appends_input_when_placeholder_missing() -> None:
    runner = AICandidateLLMRunner(backend=MockAICandidateLLMBackend())

    prompt = runner.render_prompt("Prompt without placeholder", review_input=_review_input())

    assert "Prompt without placeholder" in prompt
    assert "\"input_id\": \"AIRI-001\"" in prompt


def test_ollama_backend_sends_expected_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class _FakeResponse:
        def __enter__(self) -> "_FakeResponse":
            return self

        def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
            del exc_type, exc, tb

        def read(self) -> bytes:
            response_text = (
                "{\"batch_id\":\"AISB-001\",\"input_id\":\"AIRI-001\","
                "\"suggestions\":[]}"
            )
            return json.dumps(
                {"response": response_text},
                ensure_ascii=False,
            ).encode("utf-8")

    def _fake_urlopen(http_request: Any, timeout: int) -> _FakeResponse:
        captured["url"] = http_request.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(http_request.data.decode("utf-8"))
        return _FakeResponse()

    monkeypatch.setattr(
        "semantic_dsl_lab.services.ai_candidate_llm_runner.request.urlopen",
        _fake_urlopen,
    )

    backend = OllamaAICandidateLLMBackend(
        model="qwen3.5:4b",
        url="http://localhost:11434/api/generate",
        timeout=30,
    )
    raw_response = backend.generate(
        "prompt",
        review_input=_review_input(),
        prompt_hash="hash",
    )

    assert raw_response.status == "ok"
    assert raw_response.raw_text.startswith("{\"batch_id\"")
    assert captured["url"] == "http://localhost:11434/api/generate"
    assert captured["timeout"] == 30
    assert captured["payload"] == {
        "model": "qwen3.5:4b",
        "prompt": "prompt",
        "stream": False,
        "think": False,
    }
