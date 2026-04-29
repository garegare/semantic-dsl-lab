import json
from pathlib import Path

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateReviewInput,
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
            AICandidateInputCandidate(candidate_id="CC-001", surface="token"),
            AICandidateInputCandidate(candidate_id="CC-002", surface="トークン"),
        ],
    )


def test_validator_marks_missing_required_fields_invalid() -> None:
    batches = AICandidateSuggestionValidator().validate_payload(
        {
            "batch_id": "AISB-001",
            "input_id": "AIRI-001",
            "suggestions": [{"suggestion_id": "S-001"}],
        },
        review_inputs=[_review_input()],
    )

    assert batches[0].status == "invalid"
    assert batches[0].invalid_items


def test_validator_marks_empty_representative_concept_id_invalid() -> None:
    batches = AICandidateSuggestionValidator().validate_payload(
        {
            "batch_id": "AISB-001",
            "input_id": "AIRI-001",
            "suggestions": [
                {
                    "suggestion_id": "S-001",
                    "suggestion_type": "concept_group",
                    "representative_concept_id": "   ",
                    "canonical_name": "token",
                    "type": "entity",
                    "source_candidate_ids": ["CC-001"],
                    "confidence": 0.8,
                    "status": "needs_review",
                }
            ],
        },
        review_inputs=[_review_input()],
    )

    assert batches[0].status == "invalid"
    assert batches[0].invalid_items[0]["kind"] == "empty_representative_concept_id"


def test_validator_marks_unknown_source_candidate_ids_invalid() -> None:
    batches = AICandidateSuggestionValidator().validate_payload(
        {
            "batch_id": "AISB-001",
            "input_id": "AIRI-001",
            "suggestions": [
                {
                    "suggestion_id": "S-001",
                    "suggestion_type": "concept_group",
                    "representative_concept_id": "C_TOKEN",
                    "canonical_name": "token",
                    "type": "entity",
                    "source_candidate_ids": ["CC-999"],
                    "confidence": 0.8,
                    "status": "needs_review",
                }
            ],
        },
        review_inputs=[_review_input()],
    )

    assert batches[0].status == "invalid"
    assert batches[0].invalid_items[0]["kind"] == "unknown_source_candidate_ids"


def test_validator_normalizes_approved_status_to_needs_review() -> None:
    batches = AICandidateSuggestionValidator().validate_payload(
        {
            "batch_id": "AISB-001",
            "input_id": "AIRI-001",
            "suggestions": [
                {
                    "suggestion_id": "S-001",
                    "suggestion_type": "concept_group",
                    "representative_concept_id": "C_TOKEN",
                    "canonical_name": "token",
                    "type": "entity",
                    "source_candidate_ids": ["CC-001", "CC-002"],
                    "confidence": 0.8,
                    "status": "approved",
                }
            ],
        },
        review_inputs=[_review_input()],
    )

    assert batches[0].status == "partial"
    assert batches[0].suggestions[0].status == "needs_review"
    assert any(item["kind"] == "approved_status_normalized" for item in batches[0].invalid_items)


def test_valid_suggestion_batch_can_be_saved(tmp_path: Path) -> None:
    batches = AICandidateSuggestionValidator().validate_payload(
        {
            "batch_id": "AISB-001",
            "input_id": "AIRI-001",
            "group_id": "CSG-001",
            "suggestions": [
                {
                    "suggestion_id": "S-001",
                    "suggestion_type": "concept_group",
                    "representative_concept_id": "C_TOKEN",
                    "canonical_name": "token",
                    "type": "entity",
                    "aliases": ["トークン"],
                    "source_candidate_ids": ["CC-001", "CC-002"],
                    "raw_review_notes": ["同義語候補"],
                    "review_notes": ["同義語候補"],
                    "evidence": ["表記ゆれ"],
                    "confidence": 0.9,
                    "status": "needs_review",
                    "_semantic_guard_flags": ["note_rewrites"],
                }
            ],
        },
        review_inputs=[_review_input()],
    )

    output_path = tmp_path / "validated.json"
    output_path.write_text(
        json.dumps(
            [item.model_dump(mode="json") for item in batches],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert batches[0].status == "valid"
    assert saved[0]["suggestions"][0]["representative_concept_id"] == "C_TOKEN"
    assert saved[0]["suggestions"][0]["raw_review_notes"] == ["同義語候補"]
    assert "_semantic_guard_flags" not in saved[0]["suggestions"][0]


def test_validator_marks_empty_suggestions_partial_for_human_review() -> None:
    batches = AICandidateSuggestionValidator().validate_payload(
        {
            "batch_id": "AISB-001",
            "input_id": "AIRI-001",
            "group_id": "CSG-001",
            "suggestions": [],
        },
        review_inputs=[_review_input()],
    )

    assert batches[0].status == "partial"
    assert batches[0].suggestions == []
    assert batches[0].invalid_items[0]["reason_code"] == "empty_suggestions"
    assert batches[0].invalid_items[0]["retry_attempted"] is False
    assert batches[0].invalid_items[0]["retry_recovered"] is False
    assert batches[0].invalid_items[0]["recommended_action"] == "manual_review_input"
