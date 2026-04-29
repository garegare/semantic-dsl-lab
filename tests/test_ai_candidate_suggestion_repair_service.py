import json

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateLLMRawResponse,
    AICandidateReviewInput,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_repair_service import (
    AICandidateSuggestionRepairService,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_validator import (
    AICandidateSuggestionValidator,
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
                surface="access token",
                suggested_concept_id="C_ACCESS_TOKEN",
                suggested_type="entity",
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-003",
                surface="token",
                suggested_concept_id="C_TOKEN_GENERIC",
                suggested_type="entity",
                warnings=["weak_context_word"],
            ),
        ],
    )


def _raw_response(raw_text: str) -> AICandidateLLMRawResponse:
    return AICandidateLLMRawResponse(
        backend="mock",
        model="mock-fixed",
        input_id="AIRI-001",
        group_id="CSG-001",
        prompt_hash="hash",
        raw_text=raw_text,
        created_at="2026-04-29T00:00:00+00:00",
        status="ok",
    )


def test_repair_wraps_single_object_and_normalizes_fields() -> None:
    payload = {
        "representative_concept_id": "C_TOKEN",
        "canonical_name": "token",
        "type": "concept_split",
        "source_candidate_ids": ["CC-001"],
        "merge_candidates": ["CC-001", "token alias"],
        "separate_candidates": ["CC-002"],
        "review_notes": "note",
        "evidence": {"surface": "token", "reason": "contained"},
        "confidence": 0.8,
        "status": "approved",
    }

    repaired = AICandidateSuggestionRepairService().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    assert repaired["batch_id"] == "AISB-AIRI-001"
    assert repaired["input_id"] == "AIRI-001"
    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_id"] == "AIRI-001-S001"
    assert suggestion["suggestion_type"] == "concept_split"
    assert suggestion["type"] == "entity"
    assert suggestion["review_notes"] == ["note"]
    assert suggestion["evidence"] == ["surface: token", "reason: contained"]
    assert suggestion["status"] == "needs_review"
    assert suggestion["merge_candidate_ids"] == ["CC-001"]
    assert suggestion["merge_candidates"] == ["token", "token alias"]
    assert suggestion["separate_candidate_ids"] == ["CC-002"]
    assert suggestion["separate_candidates"] == ["access token"]


def test_repair_compiles_llm_decisions_into_full_suggestion_shape() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_split",
                "representative_candidate_id": "CC-001",
                "merge_candidate_ids": [],
                "separate_candidate_ids": ["CC-002"],
                "review_notes": "粒度差があるため分ける",
                "confidence": 0.7,
            }
        ]
    }

    repaired = AICandidateSuggestionRepairService().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert repaired["input_id"] == "AIRI-001"
    assert suggestion["representative_concept_id"] == "C_TOKEN"
    assert suggestion["canonical_name"] == "token"
    assert suggestion["type"] == "entity"
    assert suggestion["source_candidate_ids"] == ["CC-001", "CC-002"]
    assert suggestion["separate_candidates"] == ["access token"]
    assert suggestion["status"] == "needs_review"
    assert suggestion["suggestion_type"] == "concept_split"


def test_repair_preserves_unknown_source_candidate_ids_for_validator() -> None:
    payload = {
        "suggestions": [
            {
                "suggestion_id": "S-001",
                "suggestion_type": "concept_group",
                "representative_concept_id": "C_TOKEN",
                "canonical_name": "token",
                "type": "entity",
                "source_candidate_ids": ["CC-999"],
                "confidence": 0.9,
            }
        ]
    }

    repaired = AICandidateSuggestionRepairService().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )
    validated = AICandidateSuggestionValidator().validate_payload(
        repaired,
        review_inputs=[_review_input()],
    )

    assert validated[0].status == "invalid"
    assert validated[0].invalid_items[0]["kind"] == "unknown_source_candidate_ids"


def test_repair_downgrades_risky_group_merge_to_needs_human_review() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-001",
                "merge_candidate_ids": ["CC-002", "CC-003"],
                "separate_candidate_ids": [],
                "review_notes": ["initial"],
                "confidence": 0.8,
            }
        ]
    }

    repaired = AICandidateSuggestionRepairService().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "needs_human_review"
    assert suggestion["merge_candidate_ids"] == []
    assert suggestion["separate_candidate_ids"] == ["CC-002", "CC-003"]
    assert "access token" in suggestion["separate_candidates"]
    assert "token" in suggestion["separate_candidates"]
    assert any("自動統合を抑止" in note for note in suggestion["review_notes"])


def test_repair_unparsed_raw_text_becomes_invalid_batch() -> None:
    repaired = AICandidateSuggestionRepairService().repair(
        _raw_response("not json at all"),
        review_input=_review_input(),
    )
    validated = AICandidateSuggestionValidator().validate_payload(
        repaired,
        review_inputs=[_review_input()],
    )

    assert validated[0].status == "partial"
    assert any(
        item.get("reason_code") == "empty_suggestions"
        for item in validated[0].invalid_items
    )
