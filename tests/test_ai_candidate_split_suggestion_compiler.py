from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateInputSimilarity,
    AICandidateReviewInput,
)
from semantic_dsl_lab.services.ai_candidate_split_suggestion_compiler import (
    AICandidateSplitSuggestionCompiler,
)


def _candidate(
    candidate_id: str,
    surface: str,
    *,
    suggested_concept_id: str | None,
    parent_candidate_id: str | None = None,
    candidate_relation: str | None = None,
    warnings: list[str] | None = None,
    roles: list[str] | None = None,
    review_priority: int | None = None,
    confidence: float | None = None,
    suggested_type: str | None = "entity",
) -> AICandidateInputCandidate:
    return AICandidateInputCandidate(
        candidate_id=candidate_id,
        surface=surface,
        suggested_concept_id=suggested_concept_id,
        suggested_type=suggested_type,
        parent_candidate_id=parent_candidate_id,
        candidate_relation=candidate_relation,
        warnings=warnings or [],
        roles=roles or [],
        review_priority=review_priority,
        confidence=confidence,
        queue_type="split",
    )


def _split_input(
    input_id: str,
    candidates: list[AICandidateInputCandidate],
    similarities: list[AICandidateInputSimilarity] | None = None,
) -> AICandidateReviewInput:
    return AICandidateReviewInput(
        input_id=input_id,
        group_id=f"G-{input_id}",
        task="split",
        queue_type="split",
        candidates=candidates,
        similarities=similarities or [],
    )


def test_compile_rest_api_split() -> None:
    review_input = _split_input(
        "AIRI-001",
        [
            _candidate("CC-001", "REST API", suggested_concept_id="C_REST_API"),
            _candidate(
                "CC-002",
                "REST",
                suggested_concept_id="C_REST",
                parent_candidate_id="CC-001",
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
        ],
        similarities=[
            AICandidateInputSimilarity(
                left_candidate_id="CC-001",
                right_candidate_id="CC-002",
                relation_type="subspan_candidate",
                score=0.9,
            )
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])
    suggestion = artifacts.validated_batches[0].suggestions[0]

    assert suggestion.suggestion_type == "concept_split"
    assert suggestion.canonical_name == "REST API"
    assert suggestion.merge_candidate_ids == []
    assert suggestion.separate_candidate_ids == ["CC-002"]


def test_compile_token_family_split() -> None:
    review_input = _split_input(
        "AIRI-002",
        [
            _candidate("CC-001", "personal access token", suggested_concept_id="C_PAT"),
            _candidate(
                "CC-002",
                "access token",
                suggested_concept_id="C_ACCESS_TOKEN",
                parent_candidate_id="CC-001",
                candidate_relation="granularity_of",
            ),
            _candidate(
                "CC-003",
                "token",
                suggested_concept_id="C_TOKEN",
                parent_candidate_id="CC-002",
                candidate_relation="granularity_of",
                warnings=["granularity_candidate"],
            ),
            _candidate(
                "CC-004",
                "GITHUB_TOKEN",
                suggested_concept_id="C_GITHUB_TOKEN",
                parent_candidate_id="CC-002",
                candidate_relation="part_of",
            ),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])
    suggestion = artifacts.validated_batches[0].suggestions[0]

    assert suggestion.canonical_name == "personal access token"
    assert suggestion.separate_candidate_ids == ["CC-002", "CC-003", "CC-004"]


def test_compile_old_credential_prefers_less_specific_parent() -> None:
    review_input = _split_input(
        "AIRI-003",
        [
            _candidate("CC-001", "古い資格情報", suggested_concept_id="C_OLD_CREDENTIAL"),
            _candidate(
                "CC-002",
                "侵害された古い資格情報",
                suggested_concept_id="C_EXPOSED_OLD_CREDENTIAL",
                parent_candidate_id="CC-001",
                candidate_relation="granularity_of",
                warnings=["granularity_candidate"],
            ),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])
    suggestion = artifacts.validated_batches[0].suggestions[0]

    assert suggestion.canonical_name == "古い資格情報"
    assert suggestion.separate_candidate_ids == ["CC-002"]


def test_compile_keeps_context_candidates_separate_and_notes_them() -> None:
    review_input = _split_input(
        "AIRI-004",
        [
            _candidate("CC-001", "認証済み API 要求", suggested_concept_id="C_API_REQUEST"),
            _candidate(
                "CC-002",
                "API",
                suggested_concept_id="C_API",
                warnings=["weak_context_word", "subspan_candidate"],
                roles=["tool", "context"],
            ),
            _candidate(
                "CC-003",
                "API 要求",
                suggested_concept_id="C_API_REQUEST_PHRASE",
                parent_candidate_id="CC-001",
                candidate_relation="part_of",
            ),
        ],
        similarities=[
            AICandidateInputSimilarity(
                left_candidate_id="CC-001",
                right_candidate_id="CC-003",
                relation_type="parent_child_candidate",
                score=0.9,
            )
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])
    suggestion = artifacts.validated_batches[0].suggestions[0]

    assert suggestion.suggestion_type == "concept_split"
    assert suggestion.merge_candidate_ids == []
    assert "CC-002" in suggestion.separate_candidate_ids
    assert any("context/weak" in note for note in suggestion.review_notes)


def test_compile_large_batch_becomes_needs_human_review() -> None:
    review_input = _split_input(
        "AIRI-005",
        [
            _candidate(f"CC-00{index}", f"candidate-{index}", suggested_concept_id=f"C_{index}")
            for index in range(1, 7)
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])
    suggestion = artifacts.validated_batches[0].suggestions[0]

    assert suggestion.suggestion_type == "needs_human_review"
    assert artifacts.summary["needs_human_review_reason_counts"] == {
        "too_many_candidates": 1
    }


def test_compiled_split_suggestions_validate() -> None:
    review_input = _split_input(
        "AIRI-006",
        [
            _candidate("CC-001", "Azure Key Vault", suggested_concept_id="C_AKV"),
            _candidate(
                "CC-002",
                "Key Vault",
                suggested_concept_id="C_KEY_VAULT",
                parent_candidate_id="CC-001",
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    assert artifacts.validated_batches[0].status == "valid"
    assert artifacts.summary["validation_valid_batches"] == 1
