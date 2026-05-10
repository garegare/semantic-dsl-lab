from typing import Literal

from semantic_dsl_lab.models.bootstrap import (
    CandidateSimilarity,
    CandidateSimilarityGroup,
    ConceptCandidate,
    ConceptRole,
)
from semantic_dsl_lab.services.candidate_similarity_service import CandidateSimilarityService


def _concept_candidate(
    candidate_id: str,
    surface: str,
    *,
    normalization_cluster_id: str | None = None,
    suggested_type: str = "entity",
    roles: list[ConceptRole] | None = None,
    aliases: list[str] | None = None,
    heading_paths: list[list[str]] | None = None,
    source_fragment_ids: list[str] | None = None,
    source_block_ids: list[str] | None = None,
    confidence: float = 0.8,
    parent_candidate_id: str | None = None,
    candidate_relation: Literal[
        "part_of",
        "alias_of",
        "alias_candidate",
        "subspan_of",
        "granularity_of",
    ]
    | None = None,
) -> ConceptCandidate:
    return ConceptCandidate(
        candidate_id=candidate_id,
        surface=surface,
        normalization_cluster_id=normalization_cluster_id,
        suggested_concept_id=f"C_{candidate_id}",
        suggested_type=suggested_type,
        aliases=aliases or [],
        source_fragment_ids=source_fragment_ids or [],
        source_block_ids=source_block_ids or [],
        evidence=[f"{candidate_id}:evidence:{surface}"],
        roles=roles or [],
        heading_paths=heading_paths or [],
        occurrence_count=max(1, len(source_fragment_ids or [])),
        confidence=confidence,
        parent_candidate_id=parent_candidate_id,
        candidate_relation=candidate_relation,
    )


def _first_similarity(
    candidates: list[ConceptCandidate],
) -> CandidateSimilarity:
    similarities = CandidateSimilarityService().build_concept_similarities(candidates)
    assert similarities
    return similarities[0]


def _groups(candidates: list[ConceptCandidate]) -> list[CandidateSimilarityGroup]:
    service = CandidateSimilarityService()
    similarities = service.build_concept_similarities(candidates)
    return service.build_similarity_groups(candidates, similarities)


def test_normalization_match_marks_token_and_katakana_as_alias_candidate() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", "token", normalization_cluster_id="NORM-ENT-TOKEN"),
            _concept_candidate("CC-002", "トークン", normalization_cluster_id="NORM-ENT-TOKEN"),
        ]
    )

    assert similarity.relation_type == "alias_candidate"
    assert "cluster_id:NORM-ENT-TOKEN" in similarity.evidence


def test_normalization_match_marks_share_variants_as_alias_candidate() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", "共有", normalization_cluster_id="NORM-ACT-SHARE"),
            _concept_candidate("CC-002", "共有する", normalization_cluster_id="NORM-ACT-SHARE"),
        ]
    )

    assert similarity.relation_type == "alias_candidate"


def test_action_result_bridge_stays_review_or_related_instead_of_alias_merge() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate(
                "CC-001",
                "取り消す",
                normalization_cluster_id="NORM-ACT-REVOKE",
                suggested_type="action",
                roles=["object"],
            ),
            _concept_candidate(
                "CC-002",
                "取消",
                normalization_cluster_id="NORM-ACT-REVOKE",
                suggested_type="result",
                roles=["result"],
            ),
        ]
    )

    assert similarity.relation_type in {
        "needs_ai_review",
        "needs_human_review",
        "related_context_candidate",
    }


def test_subspan_candidate_detects_github_app_and_app() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", "GitHub App"),
            _concept_candidate("CC-002", "App"),
        ]
    )

    assert similarity.relation_type == "subspan_candidate"


def test_subspan_candidate_detects_personal_access_token_and_access_token() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", "personal access token"),
            _concept_candidate("CC-002", "access token"),
        ]
    )

    assert similarity.relation_type == "subspan_candidate"


def test_containment_beats_alias_for_same_cluster_granularity_pair() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate(
                "CC-001",
                "個人アクセストークン",
                normalization_cluster_id="NORM-ENT-ACCESS-TOKEN",
            ),
            _concept_candidate(
                "CC-002",
                "アクセストークン",
                normalization_cluster_id="NORM-ENT-ACCESS-TOKEN",
            ),
        ]
    )

    assert similarity.relation_type == "granularity_candidate"


def test_dotenv_file_pair_becomes_parent_child_or_subspan_candidate() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", ".env ファイル"),
            _concept_candidate("CC-002", ".env"),
        ]
    )

    assert similarity.relation_type in {"parent_child_candidate", "subspan_candidate"}


def test_granularity_candidate_detects_auth_credential_and_credential() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", "認証資格情報"),
            _concept_candidate("CC-002", "資格情報"),
        ]
    )

    assert similarity.relation_type == "granularity_candidate"


def test_granularity_candidate_detects_api_credential_and_credential() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", "API 資格情報"),
            _concept_candidate("CC-002", "資格情報"),
        ]
    )

    assert similarity.relation_type == "granularity_candidate"


def test_explicit_candidate_relation_beats_alias_like_cluster_match() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate(
                "CC-001",
                "アクセストークン",
                normalization_cluster_id="NORM-ENT-ACCESS-TOKEN",
                parent_candidate_id="CC-002",
                candidate_relation="granularity_of",
            ),
            _concept_candidate(
                "CC-002",
                "個人アクセストークン",
                normalization_cluster_id="NORM-ENT-ACCESS-TOKEN",
            ),
        ]
    )

    assert similarity.relation_type == "granularity_candidate"


def test_parent_child_candidate_detects_actions_workflow_and_actions() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate("CC-001", "GitHub Actions ワークフロー"),
            _concept_candidate("CC-002", "GitHub Actions"),
        ]
    )

    assert similarity.relation_type == "parent_child_candidate"


def test_role_match_adds_score_for_object_pairs() -> None:
    service = CandidateSimilarityService()
    with_roles = _first_similarity(
        [
            _concept_candidate("CC-001", "credential", roles=["object"]),
            _concept_candidate("CC-002", "API credential", roles=["object"]),
        ]
    )
    without_roles = _first_similarity(
        [
            _concept_candidate("CC-003", "credential"),
            _concept_candidate("CC-004", "API credential"),
        ]
    )

    assert with_roles.score > without_roles.score
    assert service.build_similarity_groups(
        [
            _concept_candidate("CC-001", "credential", roles=["object"]),
            _concept_candidate("CC-002", "API credential", roles=["object"]),
        ],
        [with_roles],
    )


def test_role_match_adds_score_for_action_pairs() -> None:
    with_roles = _first_similarity(
        [
            _concept_candidate("CC-001", "共有操作", roles=["object"], suggested_type="action"),
            _concept_candidate("CC-002", "共有", roles=["object"], suggested_type="action"),
        ]
    )
    without_roles = _first_similarity(
        [
            _concept_candidate("CC-003", "共有操作", suggested_type="action"),
            _concept_candidate("CC-004", "共有", suggested_type="action"),
        ]
    )

    assert with_roles.score > without_roles.score


def test_object_and_action_pair_does_not_become_merge_candidate_group() -> None:
    groups = _groups(
        [
            _concept_candidate(
                "CC-001",
                "共有",
                normalization_cluster_id="NORM-ACT-SHARE",
                suggested_type="entity",
                roles=["object"],
            ),
            _concept_candidate(
                "CC-002",
                "共有",
                normalization_cluster_id="NORM-ACT-SHARE",
                suggested_type="action",
                roles=["object"],
            ),
        ]
    )

    assert groups
    assert all(group.group_type != "merge_candidate" for group in groups)


def test_mixed_alias_and_granularity_component_becomes_needs_review_group() -> None:
    groups = _groups(
        [
            _concept_candidate(
                "CC-001",
                "token",
                normalization_cluster_id="NORM-ENT-TOKEN",
            ),
            _concept_candidate(
                "CC-002",
                "トークン",
                normalization_cluster_id="NORM-ENT-TOKEN",
            ),
            _concept_candidate("CC-003", "access token", roles=["object"]),
        ]
    )

    assert groups
    assert groups[0].group_type == "needs_review"


def test_same_heading_path_yields_related_context_candidate() -> None:
    similarity = _first_similarity(
        [
            _concept_candidate(
                "CC-001",
                "監査ログ",
                roles=["object"],
                heading_paths=[["監査", "保持"]],
                source_fragment_ids=["F1"],
                source_block_ids=["B1"],
            ),
            _concept_candidate(
                "CC-002",
                "保持期間",
                roles=["object"],
                heading_paths=[["監査", "保持"]],
                source_fragment_ids=["F2"],
                source_block_ids=["B1"],
            ),
        ]
    )

    assert similarity.relation_type == "related_context_candidate"


def test_evidence_proximity_alone_does_not_become_merge_candidate() -> None:
    groups = _groups(
        [
            _concept_candidate(
                "CC-001",
                "監査ログ",
                roles=["object"],
                heading_paths=[["監査", "保持"]],
                source_fragment_ids=["F1"],
                source_block_ids=["B1"],
            ),
            _concept_candidate(
                "CC-002",
                "保持期間",
                roles=["object"],
                heading_paths=[["監査", "保持"]],
                source_fragment_ids=["F2"],
                source_block_ids=["B1"],
            ),
        ]
    )

    assert groups
    assert all(group.group_type != "merge_candidate" for group in groups)
