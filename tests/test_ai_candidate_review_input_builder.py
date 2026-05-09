from typing import Literal

from semantic_dsl_lab.models.bootstrap import (
    BootstrapReviewItem,
    CandidateSimilarity,
    CandidateSimilarityGroup,
    CandidateWarning,
    ConceptCandidate,
)
from semantic_dsl_lab.services.ai_candidate_review_input_builder import (
    AICandidateReviewInputBuilder,
)

LOGIN_CONTEXTUAL_MERGE_BLOCKLIST = [
    "コード",
    "使用",
    "スクリプト",
    "セキュリティ",
    "認証",
    "ワークフロー",
]
LOGIN_PROTECTED_PHRASES = [
    "Azure Key Vault",
    "HashiCorp Vault",
    "GitHub Actions ワークフロー",
]
LOGIN_SUPPRESSED_TERMS = [
    "付与",
    "ライン",
]
LOGIN_MANUAL_TERMS = [
    "IAM",
    "ID",
]


def _candidate(
    candidate_id: str,
    surface: str,
    *,
    suggested_type: str = "entity",
    suggested_concept_id: str | None = None,
    review_priority: int = 0,
    confidence: float = 0.8,
    parent_candidate_id: str | None = None,
    roles: list[
        Literal[
            "actor",
            "object",
            "target",
            "source",
            "destination",
            "role_context",
            "event_source",
            "topic",
            "tool",
            "context",
            "result",
        ]
    ]
    | None = None,
    heading_paths: list[list[str]] | None = None,
    candidate_relation: Literal[
        "part_of",
        "alias_of",
        "alias_candidate",
        "subspan_of",
        "granularity_of",
    ]
    | None = None,
    evidence: list[str] | None = None,
    warnings: list[CandidateWarning] | None = None,
) -> ConceptCandidate:
    return ConceptCandidate(
        candidate_id=candidate_id,
        surface=surface,
        local_concept_id=f"DOC_CONCEPT:{candidate_id}",
        suggested_concept_id=suggested_concept_id or f"C_{candidate_id}",
        suggested_type=suggested_type,
        aliases=[surface.upper()],
        source_fragment_ids=[f"AF-{candidate_id}"],
        source_block_ids=[f"B-{candidate_id}"],
        evidence=evidence or [f"{candidate_id}:prefix:{surface} を確認してください。"],
        roles=roles or ["object"],
        heading_paths=heading_paths or [["Security", surface]],
        occurrence_count=1,
        confidence=confidence,
        review_priority=review_priority,
        parent_candidate_id=parent_candidate_id,
        candidate_relation=candidate_relation,
        warnings=warnings or [],
    )


def _review_item(
    candidate_id: str,
    priority: int,
    warning_label: str | None = None,
) -> BootstrapReviewItem:
    return BootstrapReviewItem(
        review_id=f"BR-{candidate_id}",
        candidate_type="concept",
        candidate_id=candidate_id,
        source_text=candidate_id,
        suggestion=candidate_id,
        review_priority=priority,
        warnings=(
            [
                CandidateWarning(
                    warning_id=f"W-{candidate_id}",
                    candidate_id=candidate_id,
                    fragment_id="AF-001",
                    warning_label=warning_label,
                    message=warning_label,
                )
            ]
            if warning_label is not None
            else []
        ),
    )


def _builder(*, max_candidates_per_input: int = 10) -> AICandidateReviewInputBuilder:
    return AICandidateReviewInputBuilder(
        max_candidates_per_input=max_candidates_per_input,
        contextual_merge_blocklist=list(LOGIN_CONTEXTUAL_MERGE_BLOCKLIST),
        protected_phrases=list(LOGIN_PROTECTED_PHRASES),
        context_terms=list(LOGIN_CONTEXTUAL_MERGE_BLOCKLIST),
        suppressed_terms=list(LOGIN_SUPPRESSED_TERMS),
        manual_terms=list(LOGIN_MANUAL_TERMS),
    )


def test_build_inputs_uses_similarity_group() -> None:
    candidates = [_candidate("CC-001", "token"), _candidate("CC-002", "トークン")]
    review_items = [_review_item("CC-001", 9), _review_item("CC-002", 8)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="alias_candidate",
            score=0.91,
            reasons=["same_normalization_cluster"],
        )
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="alias_candidate",
            score=0.91,
        )
    ]

    inputs = AICandidateReviewInputBuilder(max_candidates_per_input=10).build_inputs(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(inputs) == 1
    assert inputs[0].group_id == "CSG-001"
    assert {item.candidate_id for item in inputs[0].candidates} == {"CC-001", "CC-002"}
    assert {item.local_concept_id for item in inputs[0].candidates} == {
        "DOC_CONCEPT:CC-001",
        "DOC_CONCEPT:CC-002",
    }


def test_build_inputs_respects_max_candidates_per_input() -> None:
    candidates = [
        _candidate("CC-001", "token", review_priority=10),
        _candidate(
            "CC-002",
            "access token",
            review_priority=8,
            parent_candidate_id="CC-001",
            candidate_relation="part_of",
        ),
        _candidate("CC-003", "secret", review_priority=7),
        _candidate("CC-004", "credential", review_priority=6),
    ]
    review_items = [
        _review_item("CC-001", 10),
        _review_item("CC-002", 8),
        _review_item("CC-003", 7),
        _review_item("CC-004", 6),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002", "CC-003", "CC-004"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.7,
        )
    ]

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=2
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=groups,
    )

    inputs = (
        artifacts.ai_review_inputs
        + artifacts.ai_singleton_candidate_items
        + artifacts.ai_manual_review_items
    )
    assert inputs
    assert all(len(item.candidates) <= 2 for item in inputs)


def test_build_inputs_compresses_warning_labels_and_evidence_texts() -> None:
    candidates = [
        _candidate(
            "CC-001",
            "token",
            evidence=["CC-001:very-long-prefix:" + ("a" * 200)],
            warnings=[
                CandidateWarning(
                    warning_id="W-001",
                    candidate_id="CC-001",
                    fragment_id="AF-001",
                    warning_label="weak_candidate",
                    message="weak",
                )
            ],
        )
    ]
    review_items = [_review_item("CC-001", 9, warning_label="partial_candidate")]

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=10
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    candidate = artifacts.ai_suppressed_items[0].candidates[0]
    assert candidate.warnings == ["weak_candidate", "partial_candidate"]
    assert candidate.evidence_texts
    assert len(candidate.evidence_texts[0]) <= 120


def test_build_inputs_keeps_parent_and_child_in_same_input() -> None:
    parent = _candidate("CC-001", "token", review_priority=9)
    child = _candidate(
        "CC-002",
        "access token",
        review_priority=4,
        parent_candidate_id="CC-001",
        candidate_relation="part_of",
    )
    review_items = [_review_item("CC-001", 9), _review_item("CC-002", 4)]

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=2
    ).build_review_artifacts(
        concept_candidates=[parent, child],
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert len(artifacts.ai_manual_review_items) == 1
    assert {
        item.candidate_id for item in artifacts.ai_manual_review_items[0].candidates
    } == {"CC-001", "CC-002"}


def test_partition_splits_oversized_parent_child_component() -> None:
    candidates = [_candidate("CC-001", "token", review_priority=20)]
    review_items = [_review_item("CC-001", 20)]
    for index in range(2, 7):
        candidate_id = f"CC-00{index}"
        candidates.append(
            _candidate(
                candidate_id,
                f"token-{index}",
                review_priority=20 - index,
                parent_candidate_id="CC-001",
                candidate_relation="part_of",
            )
        )
        review_items.append(_review_item(candidate_id, 20 - index))

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=2
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    inputs = artifacts.ai_manual_review_items
    assert len(inputs) == 3
    assert all(len(item.candidates) <= 2 for item in inputs)
    assert inputs[0].candidates[0].candidate_id == "CC-001"
    assert any(
        "parents: CC-001 token" in (item.source_summary or "")
        for item in inputs[1:]
    )


def test_source_summary_includes_parent_surface_and_evidence() -> None:
    parent = _candidate(
        "CC-001",
        "token",
        review_priority=9,
        evidence=["CC-001:prefix:token を共有しないでください。"],
    )
    child = _candidate(
        "CC-002",
        "access token",
        review_priority=4,
        parent_candidate_id="CC-001",
        candidate_relation="part_of",
    )

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=1
    ).build_review_artifacts(
        concept_candidates=[parent, child],
        review_items=[_review_item("CC-001", 9), _review_item("CC-002", 4)],
        similarities=[],
        similarity_groups=[],
    )

    inputs = artifacts.ai_singleton_candidate_items + artifacts.ai_suppressed_items
    assert len(inputs) == 2
    child_input = next(
        item
        for item in inputs
        if any(candidate.candidate_id == "CC-002" for candidate in item.candidates)
    )
    assert child_input.source_summary is not None
    assert "parents: CC-001 token" in child_input.source_summary
    assert "token を共有しないでください。" in child_input.source_summary


def test_large_similarity_group_never_exceeds_max_candidates_per_input() -> None:
    candidates = [_candidate("CC-001", "token", review_priority=20)]
    review_items = [_review_item("CC-001", 20)]
    group_candidate_ids = ["CC-001"]
    for index in range(2, 8):
        candidate_id = f"CC-00{index}"
        group_candidate_ids.append(candidate_id)
        candidates.append(
            _candidate(
                candidate_id,
                f"token-{index}",
                review_priority=20 - index,
                parent_candidate_id="CC-001" if index <= 5 else None,
                candidate_relation="part_of" if index <= 5 else None,
            )
        )
        review_items.append(_review_item(candidate_id, 20 - index))

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=3
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[
            CandidateSimilarityGroup(
                group_id="CSG-001",
                candidate_ids=group_candidate_ids,
                representative_candidate_id="CC-001",
                group_type="needs_review",
                score=0.7,
            )
        ],
    )

    inputs = artifacts.ai_manual_review_items
    assert inputs
    assert all(len(item.candidates) <= 3 for item in inputs)
    assert all(item.group_id is not None for item in inputs)


def test_ungrouped_batches_never_exceed_max_candidates_per_input() -> None:
    candidates = [
        _candidate("CC-001", "token", review_priority=10),
        _candidate(
            "CC-002",
            "access token",
            review_priority=9,
            parent_candidate_id="CC-001",
            candidate_relation="part_of",
        ),
        _candidate(
            "CC-003",
            "refresh token",
            review_priority=8,
            parent_candidate_id="CC-001",
            candidate_relation="part_of",
        ),
        _candidate("CC-004", "secret", review_priority=7),
        _candidate("CC-005", "credential", review_priority=6),
    ]
    review_items = [
        _review_item("CC-001", 10),
        _review_item("CC-002", 9),
        _review_item("CC-003", 8),
        _review_item("CC-004", 7),
        _review_item("CC-005", 6),
    ]

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=2
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    inputs = artifacts.ai_manual_review_items
    assert inputs
    assert all(len(item.candidates) <= 2 for item in inputs)


def test_builder_splits_entity_and_action_candidates() -> None:
    candidates = [
        _candidate("CC-001", "token", suggested_type="entity", review_priority=9),
        _candidate("CC-002", "access token", suggested_type="entity", review_priority=8),
        _candidate("CC-003", "使用する", suggested_type="action", review_priority=7),
        _candidate("CC-004", "実行する", suggested_type="action", review_priority=6),
    ]
    review_items = [
        _review_item("CC-001", 9),
        _review_item("CC-002", 8),
        _review_item("CC-003", 7),
        _review_item("CC-004", 6),
    ]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="alias_candidate",
            score=0.9,
            reasons=["same_cluster"],
        ),
        CandidateSimilarity(
            similarity_id="CS-002",
            left_candidate_id="CC-003",
            right_candidate_id="CC-004",
            relation_type="parent_child_candidate",
            score=0.8,
            reasons=["same_action_family"],
        ),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002", "CC-003", "CC-004"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.9,
        )
    ]

    inputs = AICandidateReviewInputBuilder(max_candidates_per_input=10).build_inputs(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(inputs) == 2
    assert {candidate.suggested_type for candidate in inputs[0].candidates} in (
        {"entity"},
        {"action"},
    )
    assert {candidate.suggested_type for candidate in inputs[1].candidates} in (
        {"entity"},
        {"action"},
    )
    assert {candidate.suggested_type for candidate in inputs[0].candidates} != {
        candidate.suggested_type for candidate in inputs[1].candidates
    }


def test_heading_sentence_candidates_are_excluded_but_kept_as_context_hints() -> None:
    candidates = [
        _candidate("CC-001", "認証資格情報", review_priority=9),
        _candidate(
            "CC-002",
            "認証資格情報を安全に保管する",
            review_priority=0,
            warnings=[
                CandidateWarning(
                    warning_id="W-002",
                    candidate_id="CC-002",
                    fragment_id="AF-CC-002",
                    warning_label="heading_sentence_candidate",
                    message="heading",
                )
            ],
        ),
    ]
    review_items = [_review_item("CC-001", 9), _review_item("CC-002", 0)]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.7,
        )
    ]

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=10
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=groups,
    )

    assert len(artifacts.ai_singleton_candidate_items) == 1
    singleton_item = artifacts.ai_singleton_candidate_items[0]
    assert [candidate.candidate_id for candidate in singleton_item.candidates] == ["CC-001"]
    assert singleton_item.context_hints
    assert any("認証資格情報を安全に保管する" in hint for hint in singleton_item.context_hints)
    assert singleton_item.source_summary is not None
    assert "context:" in singleton_item.source_summary


def test_large_similarity_group_is_split_by_topic_not_input_order() -> None:
    candidates = [
        _candidate("CC-001", "token", review_priority=10),
        _candidate("CC-002", "personal access token", review_priority=9),
        _candidate("CC-003", "GitHub Actions", review_priority=8),
        _candidate("CC-004", "Actions ワークフロー", review_priority=7),
        _candidate("CC-005", "認証資格情報", review_priority=6),
        _candidate("CC-006", "機密資格情報", review_priority=5),
    ]
    review_items = [_review_item(f"CC-00{i}", 11 - i) for i in range(1, 7)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="parent_child_candidate",
            score=0.9,
            reasons=["token_family"],
        ),
        CandidateSimilarity(
            similarity_id="CS-002",
            left_candidate_id="CC-003",
            right_candidate_id="CC-004",
            relation_type="parent_child_candidate",
            score=0.9,
            reasons=["actions_family"],
        ),
        CandidateSimilarity(
            similarity_id="CS-003",
            left_candidate_id="CC-005",
            right_candidate_id="CC-006",
            relation_type="granularity_candidate",
            score=0.8,
            reasons=["credential_family"],
        ),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002", "CC-003", "CC-004", "CC-005", "CC-006"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.9,
        )
    ]

    inputs = AICandidateReviewInputBuilder(max_candidates_per_input=3).build_inputs(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    surfaces_by_input = [{candidate.surface for candidate in item.candidates} for item in inputs]
    assert {"token", "personal access token"} in surfaces_by_input
    assert {"GitHub Actions", "Actions ワークフロー"} in surfaces_by_input
    assert {"認証資格情報", "機密資格情報"} in surfaces_by_input


def test_related_context_candidate_alone_does_not_force_same_input() -> None:
    candidates = [
        _candidate("CC-001", "メール システム", review_priority=9),
        _candidate("CC-002", "古い資格情報", review_priority=8),
    ]
    review_items = [_review_item("CC-001", 9), _review_item("CC-002", 8)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="related_context_candidate",
            score=0.7,
            reasons=["same_heading_only"],
        )
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="related_candidate",
            score=0.7,
        )
    ]

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=10
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(artifacts.ai_review_inputs) == 0
    assert len(artifacts.ai_singleton_candidate_items) == 2
    assert all(len(item.candidates) == 1 for item in artifacts.ai_singleton_candidate_items)


def test_build_review_artifacts_splits_llm_manual_and_skipped() -> None:
    candidates = [
        _candidate("CC-001", "token", review_priority=9),
        _candidate("CC-002", "access token", review_priority=8),
        _candidate("CC-003", "credential", review_priority=7),
        _candidate(
            "CC-004",
            "認証資格情報を安全に保管する",
            review_priority=0,
            warnings=[
                CandidateWarning(
                    warning_id="W-004",
                    candidate_id="CC-004",
                    fragment_id="AF-004",
                    warning_label="heading_sentence_candidate",
                    message="heading",
                )
            ],
        ),
    ]
    review_items = [
        _review_item("CC-001", 9),
        _review_item("CC-002", 8),
        _review_item("CC-003", 7),
        _review_item("CC-004", 0),
    ]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="parent_child_candidate",
            score=0.9,
            reasons=["token_family"],
        )
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.9,
        )
    ]

    artifacts = AICandidateReviewInputBuilder(
        max_candidates_per_input=10
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(artifacts.ai_review_inputs) == 1
    assert {candidate.candidate_id for candidate in artifacts.ai_review_inputs[0].candidates} == {
        "CC-001",
        "CC-002",
    }
    assert len(artifacts.ai_singleton_candidate_items) == 1
    assert artifacts.ai_singleton_candidate_items[0].candidate_ids == ["CC-003"]
    assert artifacts.ai_singleton_candidate_items[0].reason_code == "protected_singleton"
    skipped_reason_codes = {item.reason_code for item in artifacts.ai_review_input_skipped}
    assert "protected_singleton" in skipped_reason_codes
    assert "context_hint_only" in skipped_reason_codes


def test_merge_queue_includes_alias_candidates_only() -> None:
    candidates = [
        _candidate("CC-001", "token", suggested_concept_id="C_TOKEN", review_priority=9),
        _candidate("CC-002", "tokens", suggested_concept_id="C_TOKEN", review_priority=8),
        _candidate(
            "CC-003",
            "トークン",
            suggested_concept_id="C_TOKEN",
            review_priority=7,
        ),
    ]
    review_items = [_review_item("CC-001", 9), _review_item("CC-002", 8), _review_item("CC-003", 7)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="alias_candidate",
            score=0.95,
            reasons=["same_normalization_cluster"],
        ),
        CandidateSimilarity(
            similarity_id="CS-002",
            left_candidate_id="CC-001",
            right_candidate_id="CC-003",
            relation_type="alias_candidate",
            score=0.95,
            reasons=["same_normalization_cluster"],
        ),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002", "CC-003"],
            representative_candidate_id="CC-001",
            group_type="alias_candidate",
            score=0.95,
        )
    ]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(artifacts.ai_merge_review_inputs) == 1
    assert artifacts.ai_merge_review_inputs[0].queue_type == "merge"
    assert artifacts.ai_merge_review_inputs[0].queue_reason in {
        "alias_relation",
        "same_suggested_concept_id",
    }
    assert len(artifacts.ai_split_review_inputs) == 0
    assert len(artifacts.ai_context_review_items) == 0


def test_split_queue_includes_rest_api_and_token_granularity_cases() -> None:
    candidates = [
        _candidate("CC-001", "REST API", review_priority=9),
        _candidate(
            "CC-002",
            "REST",
            review_priority=8,
            parent_candidate_id="CC-001",
            candidate_relation="subspan_of",
            warnings=[
                CandidateWarning(
                    warning_id="W-002",
                    candidate_id="CC-002",
                    fragment_id="AF-002",
                    warning_label="subspan_candidate",
                    message="subspan",
                )
            ],
        ),
        _candidate("CC-003", "personal access token", review_priority=7),
        _candidate(
            "CC-004",
            "access token",
            review_priority=6,
            parent_candidate_id="CC-003",
            candidate_relation="granularity_of",
        ),
        _candidate(
            "CC-005",
            "token",
            review_priority=5,
            parent_candidate_id="CC-004",
            candidate_relation="granularity_of",
            warnings=[
                CandidateWarning(
                    warning_id="W-005",
                    candidate_id="CC-005",
                    fragment_id="AF-005",
                    warning_label="granularity_candidate",
                    message="granularity",
                )
            ],
        ),
        _candidate(
            "CC-006",
            "GITHUB_TOKEN",
            review_priority=4,
            parent_candidate_id="CC-004",
            candidate_relation="part_of",
        ),
    ]
    review_items = [_review_item(f"CC-00{i}", 10 - i) for i in range(1, 7)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="subspan_candidate",
            score=0.9,
            reasons=["rest_subspan"],
        ),
        CandidateSimilarity(
            similarity_id="CS-002",
            left_candidate_id="CC-003",
            right_candidate_id="CC-004",
            relation_type="parent_child_candidate",
            score=0.88,
            reasons=["token_family"],
        ),
        CandidateSimilarity(
            similarity_id="CS-003",
            left_candidate_id="CC-004",
            right_candidate_id="CC-005",
            relation_type="granularity_candidate",
            score=0.86,
            reasons=["token_family"],
        ),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.9,
        ),
        CandidateSimilarityGroup(
            group_id="CSG-002",
            candidate_ids=["CC-003", "CC-004", "CC-005", "CC-006"],
            representative_candidate_id="CC-003",
            group_type="needs_review",
            score=0.88,
        ),
    ]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(artifacts.ai_split_review_inputs) == 2
    assert all(item.queue_type == "split" for item in artifacts.ai_split_review_inputs)
    split_surfaces = [
        {candidate.surface for candidate in item.candidates}
        for item in artifacts.ai_split_review_inputs
    ]
    assert {"REST API", "REST"} in split_surfaces
    assert {"personal access token", "access token", "token", "GITHUB_TOKEN"} in split_surfaces
    assert len(artifacts.ai_merge_review_inputs) == 0


def test_context_queue_collects_context_words_and_excludes_llm_inputs() -> None:
    candidates = [
        _candidate("CC-001", "コード", review_priority=3, roles=["context"]),
        _candidate("CC-002", "使用", review_priority=3, roles=["context"]),
        _candidate("CC-003", "スクリプト", review_priority=3, roles=["tool"]),
        _candidate("CC-004", "安全", review_priority=3, roles=["context"]),
        _candidate("CC-005", "セキュリティ", review_priority=3, roles=["context"]),
    ]
    review_items = [_review_item(f"CC-00{i}", 3) for i in range(1, 6)]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002", "CC-003", "CC-004", "CC-005"],
            representative_candidate_id="CC-001",
            group_type="related_candidate",
            score=0.6,
        )
    ]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="related_context_candidate",
            score=0.6,
            reasons=["same_heading"],
        )
    ]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert artifacts.ai_context_review_items
    assert all(item.queue_type == "context" for item in artifacts.ai_context_review_items)
    assert (
        sum(len(item.candidates) for item in artifacts.ai_context_review_items) == 5
    )
    assert len(artifacts.ai_review_inputs) == 0


def test_manual_queue_collects_low_confidence_weak_relation_candidates() -> None:
    candidates = [
        _candidate("CC-001", "cred", review_priority=1, confidence=0.3),
        _candidate("CC-002", "sec", review_priority=1, confidence=0.35),
    ]
    review_items = [_review_item("CC-001", 1), _review_item("CC-002", 1)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="needs_human_review",
            score=0.4,
            reasons=["weak_relation"],
        )
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.4,
        )
    ]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(artifacts.ai_manual_review_items) == 1
    assert artifacts.ai_manual_review_items[0].queue_type == "manual"
    assert artifacts.ai_manual_review_items[0].queue_reason == "low_confidence"
    assert len(artifacts.ai_review_inputs) == 0


def test_protected_low_confidence_split_candidate_stays_out_of_manual() -> None:
    candidates = [
        _candidate("CC-001", "GitHub Actions workflow", review_priority=5, confidence=0.3),
        _candidate(
            "CC-002",
            "Actions workflow",
            review_priority=4,
            confidence=0.32,
            parent_candidate_id="CC-001",
            candidate_relation="subspan_of",
            warnings=[
                CandidateWarning(
                    warning_id="W-002",
                    candidate_id="CC-002",
                    fragment_id="AF-002",
                    warning_label="subspan_candidate",
                    message="subspan",
                )
            ],
        ),
    ]
    review_items = [_review_item("CC-001", 5), _review_item("CC-002", 4)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="subspan_candidate",
            score=0.7,
            reasons=["surface_containment"],
        )
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.7,
        )
    ]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert len(artifacts.ai_manual_review_items) == 0
    assert len(artifacts.ai_split_review_inputs) == 1
    assert artifacts.ai_split_review_inputs[0].queue_type == "split"


def test_protected_no_similarity_same_concept_id_goes_to_merge() -> None:
    candidates = [
        _candidate(
            "CC-001",
            "Azure Key Vault",
            suggested_concept_id="C_AKV",
            review_priority=6,
        ),
        _candidate(
            "CC-002",
            "Azure KeyVault",
            suggested_concept_id="C_AKV",
            review_priority=5,
            confidence=0.4,
        ),
    ]
    review_items = [_review_item("CC-001", 6), _review_item("CC-002", 5)]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="alias_candidate",
            score=0.4,
        )
    ]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=groups,
    )

    assert len(artifacts.ai_manual_review_items) == 0
    assert len(artifacts.ai_merge_review_inputs) == 1
    assert artifacts.ai_merge_review_inputs[0].queue_reason == "same_suggested_concept_id"


def test_protected_singleton_is_kept_out_of_manual() -> None:
    candidates = [_candidate("CC-001", "GitHub Actions", review_priority=6)]
    review_items = [_review_item("CC-001", 6)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert len(artifacts.ai_singleton_candidate_items) == 1
    assert artifacts.ai_singleton_candidate_items[0].queue_reason == "protected_singleton"
    assert len(artifacts.ai_manual_review_items) == 0


def test_context_singleton_is_sent_to_context_items() -> None:
    candidates = [_candidate("CC-001", "コード", review_priority=3, roles=["context"])]
    review_items = [_review_item("CC-001", 3)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert len(artifacts.ai_context_review_items) == 1
    assert artifacts.ai_context_review_items[0].queue_reason == "context_singleton"


def test_no_similarity_product_term_singleton_is_protected() -> None:
    candidates = [
        _candidate(
            "CC-001",
            "GitHub アプリ",
            review_priority=6,
            roles=["context", "tool"],
        )
    ]
    review_items = [_review_item("CC-001", 6, warning_label="reference_derived_candidate")]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_singleton_candidate_items] == [
        "protected_singleton"
    ]
    assert artifacts.ai_manual_review_items == []


def test_no_similarity_codespaces_secret_singleton_is_protected() -> None:
    candidates = [_candidate("CC-001", "Codespaces シークレット", review_priority=6)]
    review_items = [_review_item("CC-001", 6)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_singleton_candidate_items] == [
        "protected_singleton"
    ]
    assert artifacts.ai_manual_review_items == []


def test_no_similarity_noun_phrase_singleton_is_protected() -> None:
    candidates = [_candidate("CC-001", "付与されるスコープ", review_priority=5)]
    review_items = [_review_item("CC-001", 5)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_singleton_candidate_items] == [
        "protected_singleton"
    ]
    assert artifacts.ai_manual_review_items == []


def test_generic_concept_singleton_is_sent_to_context_items() -> None:
    candidates = [_candidate("CC-001", "認証", review_priority=6, roles=["context", "target"])]
    review_items = [_review_item("CC-001", 6, warning_label="reference_derived_candidate")]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_context_review_items] == [
        "context_singleton"
    ]
    assert artifacts.ai_manual_review_items == []


def test_generic_suffix_singleton_is_sent_to_context_items() -> None:
    candidates = [
        _candidate(
            "CC-001",
            "ワークフロー",
            review_priority=6,
            roles=["context", "source", "tool"],
            warnings=[
                CandidateWarning(
                    warning_id="W-001",
                    candidate_id="CC-001",
                    fragment_id="AF-001",
                    warning_label="subspan_candidate",
                    message="subspan",
                )
            ],
        )
    ]
    review_items = [_review_item("CC-001", 6)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_context_review_items] == [
        "context_singleton"
    ]
    assert artifacts.ai_manual_review_items == []


def test_weak_short_subspan_singleton_is_suppressed() -> None:
    candidates = [
        _candidate(
            "CC-001",
            "付与",
            review_priority=5,
            warnings=[
                CandidateWarning(
                    warning_id="W-001",
                    candidate_id="CC-001",
                    fragment_id="AF-001",
                    warning_label="weak_context_word",
                    message="weak context",
                ),
                CandidateWarning(
                    warning_id="W-002",
                    candidate_id="CC-001",
                    fragment_id="AF-001",
                    warning_label="subspan_candidate",
                    message="subspan",
                ),
            ],
        )
    ]
    review_items = [_review_item("CC-001", 5)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_suppressed_items] == [
        "suppressible_singleton"
    ]
    assert artifacts.ai_manual_review_items == []


def test_short_important_acronyms_stay_manual() -> None:
    candidates = [
        _candidate("CC-001", "IAM", review_priority=6),
        _candidate("CC-002", "ID", review_priority=6),
    ]
    review_items = [_review_item("CC-001", 6), _review_item("CC-002", 6)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    manual_surfaces = {
        candidate.surface
        for item in artifacts.ai_manual_review_items
        for candidate in item.candidates
    }
    assert manual_surfaces == {"IAM", "ID"}
    assert artifacts.ai_singleton_candidate_items == []


def test_manual_terms_use_normalized_surface_keys() -> None:
    candidates = [_candidate("CC-001", "github actions workflow", review_priority=6)]
    review_items = [_review_item("CC-001", 6)]

    artifacts = AICandidateReviewInputBuilder(
        manual_terms=[" GitHub Actions Workflow "],
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    manual_surfaces = {
        candidate.surface
        for item in artifacts.ai_manual_review_items
        for candidate in item.candidates
    }
    assert manual_surfaces == {"github actions workflow"}


def test_context_terms_use_normalized_surface_keys() -> None:
    candidates = [_candidate("CC-001", "github", review_priority=6, roles=["context"])]
    review_items = [_review_item("CC-001", 6)]

    artifacts = AICandidateReviewInputBuilder(
        context_terms=[" GitHub "],
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_context_review_items] == [
        "context_singleton"
    ]


def test_suppressed_terms_use_normalized_surface_keys() -> None:
    candidates = [_candidate("CC-001", "github line", review_priority=6)]
    review_items = [_review_item("CC-001", 6)]

    artifacts = AICandidateReviewInputBuilder(
        suppressed_terms=[" GitHub Line "],
    ).build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_suppressed_items] == [
        "suppressible_singleton"
    ]


def test_profile_protected_phrase_singleton_is_kept() -> None:
    candidates = [_candidate("CC-001", "Azure Key Vault", review_priority=1, roles=["context"])]
    review_items = [_review_item("CC-001", 1)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_singleton_candidate_items] == [
        "protected_singleton"
    ]
    assert artifacts.ai_context_review_items == []


def test_profile_suppressed_term_singleton_is_suppressed() -> None:
    candidates = [_candidate("CC-001", "ライン", review_priority=6)]
    review_items = [_review_item("CC-001", 6)]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_suppressed_items] == [
        "suppressible_singleton"
    ]


def test_profile_manual_term_group_is_routed_to_manual() -> None:
    candidates = [
        _candidate("CC-001", "IAM", review_priority=6),
        _candidate("CC-002", "ID", review_priority=6),
    ]
    review_items = [_review_item("CC-001", 6), _review_item("CC-002", 6)]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.5,
        )
    ]

    artifacts = _builder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=groups,
    )

    assert [item.queue_reason for item in artifacts.ai_manual_review_items] == [
        "manual_profile_term",
        "manual_profile_term",
    ]
    assert {
        candidate.surface
        for item in artifacts.ai_manual_review_items
        for candidate in item.candidates
    } == {"IAM", "ID"}


def test_compound_technical_term_is_not_sent_to_context_items() -> None:
    candidates = [_candidate("CC-001", "GitHub Actions ワークフロー", review_priority=6)]
    review_items = [_review_item("CC-001", 6)]

    artifacts = AICandidateReviewInputBuilder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=[],
        similarity_groups=[],
    )

    assert [item.queue_reason for item in artifacts.ai_singleton_candidate_items] == [
        "protected_singleton"
    ]
    assert artifacts.ai_context_review_items == []


def test_queue_summary_counts_reasons_and_candidates() -> None:
    candidates = [
        _candidate("CC-001", "token", suggested_concept_id="C_TOKEN", review_priority=9),
        _candidate("CC-002", "トークン", suggested_concept_id="C_TOKEN", review_priority=8),
        _candidate(
            "CC-003",
            "REST",
            review_priority=7,
            parent_candidate_id="CC-004",
            candidate_relation="subspan_of",
            warnings=[
                CandidateWarning(
                    warning_id="W-003",
                    candidate_id="CC-003",
                    fragment_id="AF-003",
                    warning_label="subspan_candidate",
                    message="subspan",
                )
            ],
        ),
        _candidate("CC-004", "REST API", review_priority=8),
        _candidate("CC-005", "コード", review_priority=3, roles=["context"]),
        _candidate("CC-006", "ambiguous", review_priority=1, confidence=0.2),
    ]
    review_items = [_review_item(f"CC-00{i}", 10 - i) for i in range(1, 7)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="alias_candidate",
            score=0.9,
            reasons=["same_cluster"],
        ),
        CandidateSimilarity(
            similarity_id="CS-002",
            left_candidate_id="CC-003",
            right_candidate_id="CC-004",
            relation_type="subspan_candidate",
            score=0.88,
            reasons=["rest_subspan"],
        ),
        CandidateSimilarity(
            similarity_id="CS-003",
            left_candidate_id="CC-005",
            right_candidate_id="CC-006",
            relation_type="related_context_candidate",
            score=0.5,
            reasons=["same_heading"],
        ),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002"],
            representative_candidate_id="CC-001",
            group_type="alias_candidate",
            score=0.9,
        ),
        CandidateSimilarityGroup(
            group_id="CSG-002",
            candidate_ids=["CC-003", "CC-004"],
            representative_candidate_id="CC-004",
            group_type="needs_review",
            score=0.88,
        ),
        CandidateSimilarityGroup(
            group_id="CSG-003",
            candidate_ids=["CC-005"],
            representative_candidate_id="CC-005",
            group_type="related_candidate",
            score=0.5,
        ),
        CandidateSimilarityGroup(
            group_id="CSG-004",
            candidate_ids=["CC-006"],
            representative_candidate_id="CC-006",
            group_type="needs_review",
            score=0.2,
        ),
    ]

    artifacts = AICandidateReviewInputBuilder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    summary = artifacts.ai_review_queue_summary
    assert summary["merge_inputs"] == 1
    assert summary["split_inputs"] == 1
    assert summary["context_items"] >= 1
    assert "queue_reason_counts" in summary
    assert "merge" in summary["queue_reason_counts"]
    assert "split" in summary["queue_reason_counts"]


def test_mixed_batch_splits_context_from_split_candidates() -> None:
    candidates = [
        _candidate("CC-001", "認証済み API 要求", suggested_concept_id="C_API", review_priority=9),
        _candidate(
            "CC-002",
            "API",
            suggested_concept_id="C_API",
            review_priority=8,
            roles=["tool", "context", "target"],
            warnings=[
                CandidateWarning(
                    warning_id="W-002",
                    candidate_id="CC-002",
                    fragment_id="AF-002",
                    warning_label="weak_context_word",
                    message="context",
                ),
                CandidateWarning(
                    warning_id="W-002B",
                    candidate_id="CC-002",
                    fragment_id="AF-002",
                    warning_label="subspan_candidate",
                    message="subspan",
                ),
            ],
        ),
        _candidate(
            "CC-003",
            "API 要求",
            suggested_concept_id="C_API",
            review_priority=7,
            warnings=[
                CandidateWarning(
                    warning_id="W-003",
                    candidate_id="CC-003",
                    fragment_id="AF-003",
                    warning_label="reference_derived_candidate",
                    message="reference",
                ),
                CandidateWarning(
                    warning_id="W-003B",
                    candidate_id="CC-003",
                    fragment_id="AF-003",
                    warning_label="subspan_candidate",
                    message="subspan",
                ),
            ],
        ),
        _candidate(
            "CC-004",
            "要求",
            review_priority=6,
            warnings=[
                CandidateWarning(
                    warning_id="W-004",
                    candidate_id="CC-004",
                    fragment_id="AF-004",
                    warning_label="reference_derived_candidate",
                    message="reference",
                ),
                CandidateWarning(
                    warning_id="W-004B",
                    candidate_id="CC-004",
                    fragment_id="AF-004",
                    warning_label="granularity_candidate",
                    message="granularity",
                ),
            ],
        ),
        _candidate("CC-005", "使用", review_priority=5, roles=["context"]),
        _candidate("CC-006", "スクリプト", review_priority=4, roles=["tool"]),
    ]
    review_items = [_review_item(f"CC-00{i}", 10 - i) for i in range(1, 7)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="subspan_candidate",
            score=0.9,
            reasons=["api_subspan"],
        ),
        CandidateSimilarity(
            similarity_id="CS-002",
            left_candidate_id="CC-001",
            right_candidate_id="CC-003",
            relation_type="subspan_candidate",
            score=0.9,
            reasons=["api_subspan"],
        ),
        CandidateSimilarity(
            similarity_id="CS-003",
            left_candidate_id="CC-001",
            right_candidate_id="CC-004",
            relation_type="granularity_candidate",
            score=0.9,
            reasons=["api_granularity"],
        ),
        CandidateSimilarity(
            similarity_id="CS-004",
            left_candidate_id="CC-002",
            right_candidate_id="CC-005",
            relation_type="related_context_candidate",
            score=0.7,
            reasons=["usage_context"],
        ),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002", "CC-003", "CC-004", "CC-005", "CC-006"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.9,
        )
    ]

    artifacts = AICandidateReviewInputBuilder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert any(
        {candidate.surface for candidate in item.candidates}
        == {"認証済み API 要求", "API", "API 要求", "要求"}
        for item in artifacts.ai_split_review_inputs
    )
    assert len(artifacts.ai_manual_review_items) == 0
    context_surfaces = {
        candidate.surface
        for item in artifacts.ai_context_review_items
        for candidate in item.candidates
    }
    assert context_surfaces == {"使用", "スクリプト"}


def test_mixed_batch_splits_context_and_detaches_short_reference_candidate() -> None:
    candidates = [
        _candidate("CC-001", "認証資格情報", review_priority=9),
        _candidate("CC-002", "暗号化されていない認証資格情報", review_priority=8),
        _candidate(
            "CC-003",
            "コード",
            review_priority=7,
            roles=["target", "context"],
        ),
        _candidate(
            "CC-004",
            "認証",
            review_priority=6,
            roles=["target", "context"],
            warnings=[
                CandidateWarning(
                    warning_id="W-004",
                    candidate_id="CC-004",
                    fragment_id="AF-004",
                    warning_label="reference_derived_candidate",
                    message="reference",
                ),
            ],
        ),
    ]
    review_items = [_review_item(f"CC-00{i}", 10 - i) for i in range(1, 5)]
    similarities = [
        CandidateSimilarity(
            similarity_id="CS-001",
            left_candidate_id="CC-001",
            right_candidate_id="CC-002",
            relation_type="granularity_candidate",
            score=0.86,
            reasons=["surface_containment"],
        ),
        CandidateSimilarity(
            similarity_id="CS-002",
            left_candidate_id="CC-001",
            right_candidate_id="CC-003",
            relation_type="related_context_candidate",
            score=0.7,
            reasons=["same_fragment"],
        ),
        CandidateSimilarity(
            similarity_id="CS-003",
            left_candidate_id="CC-004",
            right_candidate_id="CC-001",
            relation_type="subspan_candidate",
            score=0.8,
            reasons=["surface_containment"],
        ),
        CandidateSimilarity(
            similarity_id="CS-004",
            left_candidate_id="CC-004",
            right_candidate_id="CC-002",
            relation_type="subspan_candidate",
            score=0.8,
            reasons=["surface_containment"],
        ),
    ]
    groups = [
        CandidateSimilarityGroup(
            group_id="CSG-001",
            candidate_ids=["CC-001", "CC-002", "CC-003", "CC-004"],
            representative_candidate_id="CC-001",
            group_type="needs_review",
            score=0.86,
        )
    ]

    artifacts = AICandidateReviewInputBuilder().build_review_artifacts(
        concept_candidates=candidates,
        review_items=review_items,
        similarities=similarities,
        similarity_groups=groups,
    )

    assert any(
        {candidate.surface for candidate in item.candidates}
        == {"認証資格情報", "暗号化されていない認証資格情報"}
        and item.queue_type == "split"
        for item in artifacts.ai_split_review_inputs
    )
    assert any(
        {candidate.surface for candidate in item.candidates} == {"コード"}
        for item in artifacts.ai_context_review_items
    )
    assert any(
        {candidate.surface for candidate in item.candidates} == {"認証"}
        for item in artifacts.ai_context_review_items
    )
    assert all(
        {candidate.surface for candidate in item.candidates} != {"認証"}
        for item in artifacts.ai_manual_review_items
    )
