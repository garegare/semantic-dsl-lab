import json
from pathlib import Path

from semantic_dsl_lab.models.bootstrap import (
    AICandidateReviewInput,
    AICandidateSuggestionBatch,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_validator import (
    AICandidateSuggestionValidator,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PROMPT_TEMPLATE_PATH = REPO_ROOT / "prompts" / "ai_candidate_review_prompt.md"
INPUT_SAMPLE_PATH = REPO_ROOT / "tests" / "fixtures" / "ai_candidate_review" / "input_sample.json"
SUGGESTION_SAMPLE_PATH = (
    REPO_ROOT / "tests" / "fixtures" / "ai_candidate_review" / "suggestion_sample.json"
)


def test_suggestion_sample_is_valid_batch_schema() -> None:
    batch = AICandidateSuggestionBatch.model_validate_json(
        SUGGESTION_SAMPLE_PATH.read_text(encoding="utf-8")
    )

    assert batch.status == "valid"
    assert all(suggestion.status == "needs_review" for suggestion in batch.suggestions)


def test_suggestion_sample_uses_only_source_candidate_ids_from_input_sample() -> None:
    review_input = AICandidateReviewInput.model_validate_json(
        INPUT_SAMPLE_PATH.read_text(encoding="utf-8")
    )
    batch = AICandidateSuggestionBatch.model_validate_json(
        SUGGESTION_SAMPLE_PATH.read_text(encoding="utf-8")
    )

    allowed_candidate_ids = {candidate.candidate_id for candidate in review_input.candidates}
    used_candidate_ids = {
        candidate_id
        for suggestion in batch.suggestions
        for candidate_id in suggestion.source_candidate_ids
    }

    assert used_candidate_ids
    assert used_candidate_ids <= allowed_candidate_ids


def test_suggestion_sample_passes_validator_against_input_sample() -> None:
    review_input = AICandidateReviewInput.model_validate_json(
        INPUT_SAMPLE_PATH.read_text(encoding="utf-8")
    )
    payload = json.loads(SUGGESTION_SAMPLE_PATH.read_text(encoding="utf-8"))

    batches = AICandidateSuggestionValidator().validate_payload(
        payload,
        review_inputs=[review_input],
    )

    assert len(batches) == 1
    assert batches[0].status == "valid"
    assert not batches[0].invalid_items


def test_prompt_template_includes_manual_llm_constraints() -> None:
    prompt = PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")

    assert "JSON only" in prompt
    assert "`representative_candidate_id`" in prompt
    assert "`merge_candidate_ids`" in prompt
    assert "`separate_candidate_ids`" in prompt
    assert "`source_candidate_ids`" in prompt
    assert "返さなくてよい" in prompt
    assert "機械処理側で補完する" in prompt
    assert "approved" in prompt
    assert "review_notes" in prompt
