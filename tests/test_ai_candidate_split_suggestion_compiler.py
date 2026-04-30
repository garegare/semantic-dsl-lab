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
    confidence: float | None = 0.8,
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


def _similarity(
    left_candidate_id: str,
    right_candidate_id: str,
    relation_type: str,
    score: float = 0.9,
) -> AICandidateInputSimilarity:
    return AICandidateInputSimilarity(
        left_candidate_id=left_candidate_id,
        right_candidate_id=right_candidate_id,
        relation_type=relation_type,
        score=score,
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
        [_similarity("CC-001", "CC-002", "subspan_candidate")],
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
                parent_candidate_id="CC-001",
                candidate_relation="granularity_of",
                warnings=["granularity_candidate"],
            ),
            _candidate(
                "CC-004",
                "GITHUB_TOKEN",
                suggested_concept_id="C_GITHUB_TOKEN",
                parent_candidate_id="CC-001",
                candidate_relation="part_of",
            ),
        ],
        [
            _similarity("CC-001", "CC-002", "granularity_candidate"),
            _similarity("CC-001", "CC-003", "granularity_candidate"),
            _similarity("CC-001", "CC-004", "parent_child_candidate"),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    suggestion = artifacts.validated_batches[0].suggestions[0]
    assert suggestion.canonical_name == "personal access token"
    assert suggestion.separate_candidates == [
        "access token",
        "token",
        "GITHUB_TOKEN",
    ]
    assert suggestion.suggestion_type == "concept_split"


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
        [_similarity("CC-001", "CC-002", "granularity_candidate")],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    suggestion = artifacts.validated_batches[0].suggestions[0]
    assert suggestion.canonical_name == "古い資格情報"
    assert suggestion.separate_candidate_ids == ["CC-002"]


def test_compile_verb_like_fragments_to_suppressed_items() -> None:
    review_input = _split_input(
        "AIRI-004",
        [
            _candidate("CC-001", "格納し", suggested_concept_id="C_STORE", suggested_type="action"),
            _candidate("CC-002", "格納したり", suggested_concept_id="C_STORE_ALT"),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    assert artifacts.compiled_payloads == []
    assert [item.reason_code for item in artifacts.suppressed_items] == ["verb_like_fragment"]
    assert artifacts.suppressed_items[0].candidate_ids == ["CC-001", "CC-002"]
    resolution_counts = artifacts.summary["non_llm_resolution_counts"]
    assert isinstance(resolution_counts, dict)
    assert resolution_counts["suppressed"] == 1


def test_compile_context_words_to_context_review_items() -> None:
    review_input = _split_input(
        "AIRI-005",
        [
            _candidate("CC-001", "コード", suggested_concept_id="C_CODE", roles=["context"]),
            _candidate(
                "CC-002",
                "使用",
                suggested_concept_id="C_USAGE",
                warnings=["weak_context_word"],
            ),
            _candidate("CC-003", "スクリプト", suggested_concept_id="C_SCRIPT", roles=["tool"]),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    assert artifacts.compiled_payloads == []
    assert [item.reason_code for item in artifacts.context_review_items] == ["context_candidate"]
    assert artifacts.context_review_items[0].candidate_ids == ["CC-001", "CC-002", "CC-003"]


def test_compile_product_conflict_items_without_mixing_split_suggestion() -> None:
    review_input = _split_input(
        "AIRI-006",
        [
            _candidate("CC-001", "Azure Key Vault", suggested_concept_id="C_AKV"),
            _candidate("CC-002", "HashiCorp Vault", suggested_concept_id="C_HCP_VAULT"),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    assert artifacts.compiled_payloads == []
    assert [item.reason_code for item in artifacts.product_conflict_items] == [
        "vendor_product_conflict"
    ]
    assert artifacts.product_conflict_items[0].candidate_ids == ["CC-001", "CC-002"]


def test_compile_same_vendor_product_family_stays_split() -> None:
    review_input = _split_input(
        "AIRI-007",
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
        [_similarity("CC-001", "CC-002", "subspan_candidate")],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    suggestion = artifacts.validated_batches[0].suggestions[0]
    assert suggestion.canonical_name == "Azure Key Vault"
    assert suggestion.separate_candidate_ids == ["CC-002"]


def test_compile_large_component_resplits_and_suppresses_hub() -> None:
    review_input = _split_input(
        "AIRI-008",
        [
            _candidate("CC-001", "GitHub", suggested_concept_id="C_GITHUB", roles=["context"]),
            _candidate("CC-002", "GitHub Actions workflow", suggested_concept_id="C_GHA_WORKFLOW"),
            _candidate(
                "CC-003",
                "Actions workflow",
                suggested_concept_id="C_ACTIONS_WORKFLOW",
                parent_candidate_id="CC-002",
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
            _candidate("CC-004", "GitHub Actions secret", suggested_concept_id="C_GHA_SECRET"),
            _candidate(
                "CC-005",
                "Actions secret",
                suggested_concept_id="C_ACTIONS_SECRET",
                parent_candidate_id="CC-004",
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
            _candidate("CC-006", "GitHub App", suggested_concept_id="C_GITHUB_APP"),
            _candidate(
                "CC-007",
                "GitHub アプリ",
                suggested_concept_id="C_GITHUB_APP_JA",
                parent_candidate_id="CC-006",
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
            _candidate("CC-008", "Codespaces secret", suggested_concept_id="C_CODESPACES_SECRET"),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    canonical_names = sorted(
        batch.suggestions[0].canonical_name for batch in artifacts.validated_batches
    )
    assert canonical_names == sorted([
        "Codespaces secret",
        "GitHub Actions secret",
        "GitHub Actions workflow",
        "GitHub App",
    ])
    assert artifacts.context_review_items[0].candidate_ids == ["CC-001"]
    assert artifacts.summary["manual_items"] == 0


def test_manual_is_reserved_for_ambiguous_representative() -> None:
    review_input = _split_input(
        "AIRI-009",
        [
            _candidate("CC-001", "vault", suggested_concept_id=None, confidence=0.8),
            _candidate("CC-002", "vault", suggested_concept_id=None, confidence=0.8),
        ],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    assert artifacts.manual_review_items
    assert artifacts.manual_review_items[0].reason_code == "ambiguous_representative"


def test_compiled_split_suggestions_validate() -> None:
    review_input = _split_input(
        "AIRI-010",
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
        [_similarity("CC-001", "CC-002", "subspan_candidate")],
    )

    artifacts = AICandidateSplitSuggestionCompiler().compile(review_inputs=[review_input])

    assert artifacts.validated_batches[0].status == "valid"
    assert artifacts.summary["validation_valid_batches"] == 1
