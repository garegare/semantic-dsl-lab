import re
from collections import defaultdict
from collections.abc import Iterable
from itertools import combinations
from typing import Any, Literal, cast

from semantic_dsl_lab.models.bootstrap import (
    AICandidateReviewInput,
    CandidateSimilarity,
    CandidateSimilarityGroup,
    ConceptCandidate,
)
from semantic_dsl_lab.models.engine_policy import SimilarityPolicy
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository
from semantic_dsl_lab.services.ai_candidate_review_input_builder import (
    AICandidateReviewInputBuilder,
)
from semantic_dsl_lab.services.normalization_service import NormalizationService


class CandidateSimilarityService:
    """bootstrap 候補の機械的な類似候補整理を行う。"""

    GroupType = Literal[
        "merge_candidate",
        "alias_candidate",
        "parent_child_candidate",
        "related_candidate",
        "needs_review",
    ]
    RelationType = Literal[
        "same_surface",
        "alias_candidate",
        "parent_child_candidate",
        "subspan_candidate",
        "granularity_candidate",
        "related_context_candidate",
        "needs_ai_review",
        "needs_human_review",
    ]

    GENERIC_CONTEXT_SURFACES = {
        "app",
        "apps",
        "file",
        "workflow",
        "ワークフロー",
        "ファイル",
    }
    SHORT_GENERIC_SURFACES = {
        "app",
        "workflow",
        "ワークフロー",
    }
    ROLE_CONFLICT_TYPES = {
        ("action", "entity"),
        ("action", "event"),
        ("entity", "event"),
    }
    ACTION_ALIAS_SUFFIXES = (
        "する",
        "した",
        "して",
        "される",
        "された",
        "されて",
        "します",
        "している",
    )
    PARTIAL_RELATION_TYPES = {
        "part_of",
        "subspan_of",
        "granularity_of",
    }

    def __init__(
        self,
        normalization_service: NormalizationService | None = None,
        *,
        similarity_policy: SimilarityPolicy | None = None,
        engine_policy_repository: EnginePolicyRepository | None = None,
    ) -> None:
        self.normalization_service = normalization_service or NormalizationService()
        self.ai_candidate_review_input_builder = AICandidateReviewInputBuilder()
        repository = engine_policy_repository or EnginePolicyRepository()
        policy = similarity_policy or repository.load_similarity_policy()
        self.score_weights = policy.score_weights
        self.relation_thresholds = policy.relation_thresholds
        self.__class__ = self._build_configured_class(policy)

    @classmethod
    def _build_configured_class(
        cls,
        policy: SimilarityPolicy,
    ) -> type["CandidateSimilarityService"]:
        configured = cast(Any, type(f"{cls.__name__}Configured", (cls,), {}))
        configured.GENERIC_CONTEXT_SURFACES = set(policy.generic_context_surfaces)
        configured.SHORT_GENERIC_SURFACES = set(policy.short_generic_surfaces)
        configured.ROLE_CONFLICT_TYPES = {
            tuple(conflict) for conflict in policy.role_conflict_types if len(conflict) == 2
        }
        configured.ACTION_ALIAS_SUFFIXES = tuple(policy.action_alias_suffixes)
        configured.PARTIAL_RELATION_TYPES = set(policy.partial_relation_types)
        return cast(type["CandidateSimilarityService"], configured)

    def analyze_concept_candidates(
        self,
        concept_candidates: list[ConceptCandidate],
    ) -> tuple[
        list[CandidateSimilarity],
        list[CandidateSimilarityGroup],
        list[AICandidateReviewInput],
    ]:
        similarities = self.build_concept_similarities(concept_candidates)
        groups = self.build_similarity_groups(concept_candidates, similarities)
        ai_inputs: list[AICandidateReviewInput] = []
        return similarities, groups, ai_inputs

    def build_concept_similarities(
        self,
        concept_candidates: list[ConceptCandidate],
    ) -> list[CandidateSimilarity]:
        similarities: list[CandidateSimilarity] = []
        for index, (left, right) in enumerate(combinations(concept_candidates, 2), start=1):
            similarity = self._score_candidate_pair(
                left=left,
                right=right,
                similarity_id=f"CS-{index:04d}",
            )
            if similarity is not None:
                similarities.append(similarity)
        return similarities

    def build_similarity_groups(
        self,
        concept_candidates: list[ConceptCandidate],
        similarities: list[CandidateSimilarity],
    ) -> list[CandidateSimilarityGroup]:
        candidate_by_id = {candidate.candidate_id: candidate for candidate in concept_candidates}
        adjacency: dict[str, set[str]] = defaultdict(set)
        similarity_by_pair: dict[frozenset[str], CandidateSimilarity] = {}
        for similarity in similarities:
            if similarity.score < self.relation_thresholds.graph_link_min:
                continue
            pair_key = frozenset(
                (similarity.left_candidate_id, similarity.right_candidate_id)
            )
            similarity_by_pair[pair_key] = similarity
            adjacency[similarity.left_candidate_id].add(similarity.right_candidate_id)
            adjacency[similarity.right_candidate_id].add(similarity.left_candidate_id)

        groups: list[CandidateSimilarityGroup] = []
        visited: set[str] = set()
        for candidate in concept_candidates:
            if candidate.candidate_id in visited or candidate.candidate_id not in adjacency:
                continue
            stack = [candidate.candidate_id]
            component: list[str] = []
            while stack:
                current = stack.pop()
                if current in visited:
                    continue
                visited.add(current)
                component.append(current)
                stack.extend(sorted(adjacency[current] - visited))
            if len(component) < 2:
                continue
            relations = [
                similarity_by_pair[frozenset((left_id, right_id))]
                for left_id, right_id in combinations(sorted(component), 2)
                if frozenset((left_id, right_id)) in similarity_by_pair
            ]
            if not relations:
                continue
            representative = self._representative_candidate_id(component, candidate_by_id)
            group_type = self._group_type_for_relations(relations)
            score = round(max(similarity.score for similarity in relations), 3)
            reasons = self._dedupe(
                reason for similarity in relations for reason in similarity.reasons
            )
            warnings = self._dedupe(
                [
                    warning
                    for similarity in relations
                    if (warning := self._review_warning_for_similarity(similarity)) is not None
                ]
            )
            groups.append(
                CandidateSimilarityGroup(
                    group_id=f"CSG-{len(groups) + 1:03d}",
                    candidate_ids=sorted(component),
                    representative_candidate_id=representative,
                    group_type=group_type,
                    score=score,
                    reasons=reasons,
                    warnings=warnings,
                )
            )
        return groups

    def _score_candidate_pair(
        self,
        *,
        left: ConceptCandidate,
        right: ConceptCandidate,
        similarity_id: str,
    ) -> CandidateSimilarity | None:
        left_surface = self._normalized_surface(left.surface)
        right_surface = self._normalized_surface(right.surface)
        left_canonical = self._canonical_surface(left.surface)
        right_canonical = self._canonical_surface(right.surface)
        left_aliases = self._expanded_aliases(left)
        right_aliases = self._expanded_aliases(right)
        left_tokens = self._surface_tokens(left.surface)
        right_tokens = self._surface_tokens(right.surface)

        score = 0.0
        reasons: list[str] = []
        evidence: list[str] = []

        same_cluster = bool(
            left.normalization_cluster_id
            and left.normalization_cluster_id == right.normalization_cluster_id
        )
        if same_cluster:
            score += self.score_weights.same_cluster
            reasons.append("same_normalization_cluster")
            evidence.append(f"cluster_id:{left.normalization_cluster_id}")
        same_normalized_surface = left_surface == right_surface
        same_canonical_surface = left_canonical == right_canonical
        if same_normalized_surface:
            score += self.score_weights.same_normalized_surface
            reasons.append("normalized_surface_match")
            evidence.append(f"normalized_surface:{left_surface}")
        elif same_canonical_surface:
            score += self.score_weights.same_canonical_surface
            reasons.append("canonical_surface_match")
            evidence.append(f"canonical_surface:{left_canonical}")
        alias_overlap = sorted(left_aliases.intersection(right_aliases))
        if alias_overlap:
            score += self.score_weights.alias_overlap
            reasons.append("alias_overlap")
            evidence.extend(f"alias:{surface}" for surface in alias_overlap[:3])

        containment = self._containment_relation(
            left=left,
            right=right,
            left_tokens=left_tokens,
            right_tokens=right_tokens,
        )
        if containment is not None:
            score += self.score_weights.containment
            reasons.append("surface_containment")
            evidence.append(containment)

        token_overlap_ratio, shared_tokens = self._token_overlap(left_tokens, right_tokens)
        if token_overlap_ratio >= self.relation_thresholds.token_overlap_high:
            score += self.score_weights.token_overlap_high
            reasons.append("high_token_jaccard")
            evidence.append(f"token_jaccard:{token_overlap_ratio:.3f}")
        elif token_overlap_ratio >= self.relation_thresholds.token_overlap_medium:
            score += self.score_weights.token_overlap_medium
            reasons.append("token_overlap")
            evidence.append(f"token_jaccard:{token_overlap_ratio:.3f}")
        if shared_tokens:
            evidence.extend(f"shared_token:{token}" for token in shared_tokens[:3])

        same_roles = bool(set(left.roles).intersection(right.roles))
        if same_roles:
            score += self.score_weights.same_roles
            reasons.append("role_match")
            evidence.append(
                "shared_roles:" + ",".join(sorted(set(left.roles).intersection(right.roles)))
            )
        same_suggested_type = left.suggested_type == right.suggested_type
        if same_suggested_type:
            score += self.score_weights.same_suggested_type
            reasons.append("suggested_type_match")
            evidence.append(f"suggested_type:{left.suggested_type}")

        same_heading_path = self._shared_heading_paths(left, right)
        if same_heading_path:
            score += self.score_weights.same_heading_path
            reasons.append("same_heading_path")
            evidence.append(f"heading_path:{same_heading_path[0]}")
        if set(left.source_fragment_ids).intersection(right.source_fragment_ids):
            score += self.score_weights.same_fragment
            reasons.append("same_fragment")
            evidence.append(
                "source_fragment:"
                + sorted(set(left.source_fragment_ids).intersection(right.source_fragment_ids))[0]
            )
        elif set(left.source_block_ids).intersection(right.source_block_ids):
            score += self.score_weights.same_source_block
            reasons.append("same_source_block")
            evidence.append(
                "source_block:"
                + sorted(set(left.source_block_ids).intersection(right.source_block_ids))[0]
            )

        if self._types_conflict(left.suggested_type, right.suggested_type):
            score -= self.score_weights.type_conflict_penalty
            reasons.append("role_conflict")
            evidence.append(
                f"type_conflict:{left.suggested_type}:{right.suggested_type}"
            )
        elif not same_suggested_type:
            score -= self.score_weights.type_mismatch_penalty
            reasons.append("suggested_type_mismatch")
            evidence.append(
                f"type_mismatch:{left.suggested_type}:{right.suggested_type}"
            )
        if self._has_warning_label(left, right, {"reference_derived_candidate", "url_derived"}):
            score -= self.score_weights.reference_warning_penalty
            reasons.append("reference_warning")
            evidence.append("warning:reference_or_url_derived")
        if self._is_short_generic(left.surface) or self._is_short_generic(right.surface):
            score -= self.score_weights.generic_surface_penalty
            reasons.append("generic_surface_penalty")
            evidence.append("warning:short_generic_surface")

        score = max(0.0, min(score, 1.0))
        relation_type = self._relation_type(
            left=left,
            right=right,
            score=score,
            same_cluster=same_cluster,
            same_normalized_surface=same_normalized_surface,
            same_canonical_surface=same_canonical_surface,
            containment=containment,
            token_overlap_ratio=token_overlap_ratio,
            shared_tokens=shared_tokens,
            same_roles=same_roles,
            same_suggested_type=same_suggested_type,
            same_heading_path=bool(same_heading_path),
        )
        if relation_type is None:
            return None
        confidence = round(min(score, max(left.confidence, right.confidence, 0.0)), 3)
        return CandidateSimilarity(
            similarity_id=similarity_id,
            left_candidate_id=left.candidate_id,
            right_candidate_id=right.candidate_id,
            relation_type=relation_type,
            score=round(score, 3),
            reasons=self._dedupe(reasons),
            evidence=self._dedupe(evidence),
            confidence=confidence,
        )

    def _relation_type(
        self,
        *,
        left: ConceptCandidate,
        right: ConceptCandidate,
        score: float,
        same_cluster: bool,
        same_normalized_surface: bool,
        same_canonical_surface: bool,
        containment: str | None,
        token_overlap_ratio: float,
        shared_tokens: list[str],
        same_roles: bool,
        same_suggested_type: bool,
        same_heading_path: bool,
    ) -> RelationType | None:
        type_conflict = self._types_conflict(left.suggested_type, right.suggested_type)
        if same_normalized_surface and same_suggested_type:
            return "same_surface"
        explicit_partial_relation = self._explicit_partial_relation_type(left, right)
        if explicit_partial_relation is not None and same_suggested_type and not type_conflict:
            return explicit_partial_relation
        if (
            same_cluster
            and same_suggested_type
            and not type_conflict
            and self._is_inflectional_alias_pair(left.surface, right.surface)
        ):
            return "alias_candidate"
        if containment is not None and same_suggested_type and not type_conflict:
            if self._is_parent_child_pair(left.surface, right.surface):
                return "parent_child_candidate"
            if self._is_granularity_pair(left.surface, right.surface):
                return "granularity_candidate"
            return "subspan_candidate"
        if same_cluster and same_suggested_type and not type_conflict:
            return "alias_candidate"
        if (
            token_overlap_ratio >= self.relation_thresholds.token_overlap_high
            and same_suggested_type
            and same_roles
            and len(self._surface_tokens(left.surface)) != len(self._surface_tokens(right.surface))
        ):
            return "granularity_candidate"
        if (same_cluster or same_canonical_surface) and not same_suggested_type:
            return (
                "needs_human_review"
                if score >= self.relation_thresholds.type_mismatch_review
                else "needs_ai_review"
            )
        if score >= self.relation_thresholds.type_conflict_review and type_conflict:
            return "needs_human_review"
        if (
            score >= self.relation_thresholds.needs_ai_review
            and shared_tokens
            and not type_conflict
        ):
            return "needs_ai_review"
        if same_heading_path and score >= self.relation_thresholds.same_heading_context:
            return "related_context_candidate"
        if score >= self.relation_thresholds.related_context and shared_tokens:
            return "related_context_candidate"
        return None

    def _group_type_for_relations(
        self,
        relations: list[CandidateSimilarity],
    ) -> GroupType:
        relation_types = {relation.relation_type for relation in relations}
        merge_relation_types = {"same_surface", "alias_candidate"}
        split_relation_types = {
            "parent_child_candidate",
            "subspan_candidate",
            "granularity_candidate",
        }
        if "needs_human_review" in relation_types or "needs_ai_review" in relation_types:
            return "needs_review"
        if relation_types.intersection(merge_relation_types) and relation_types.intersection(
            split_relation_types
        ):
            return "needs_review"
        if "same_surface" in relation_types:
            return "merge_candidate"
        if "alias_candidate" in relation_types:
            return "alias_candidate"
        if split_relation_types.intersection(relation_types):
            return "parent_child_candidate"
        return "related_candidate"

    def _representative_candidate_id(
        self,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> str | None:
        ranked = sorted(
            (
                candidate_by_id[candidate_id]
                for candidate_id in candidate_ids
                if candidate_id in candidate_by_id
            ),
            key=lambda candidate: (
                len(self._normalized_surface(candidate.surface)),
                candidate.confidence,
                candidate.occurrence_count,
            ),
            reverse=True,
        )
        return None if not ranked else ranked[0].candidate_id

    def _shared_heading_paths(
        self,
        left: ConceptCandidate,
        right: ConceptCandidate,
    ) -> list[str]:
        left_paths = {" > ".join(path) for path in left.heading_paths if path}
        right_paths = {" > ".join(path) for path in right.heading_paths if path}
        return sorted(left_paths.intersection(right_paths))

    def _surface_tokens(self, surface: str) -> list[str]:
        normalized = self._normalized_surface(surface)
        if not normalized:
            return []
        fragments = re.findall(
            r"\.[a-z0-9_]+|[a-z0-9_]+|[ァ-ヶー]+|[一-龠々]+|[ぁ-ゖ]+",
            normalized,
        )
        return self._dedupe(fragment for fragment in fragments if fragment)

    def _containment_relation(
        self,
        *,
        left: ConceptCandidate,
        right: ConceptCandidate,
        left_tokens: list[str],
        right_tokens: list[str],
    ) -> str | None:
        left_surface = self._normalized_surface(left.surface)
        right_surface = self._normalized_surface(right.surface)
        if left_surface == right_surface:
            return None
        if left_surface and left_surface in right_surface:
            return f"surface_contains:{right.candidate_id}:{left.candidate_id}"
        if right_surface and right_surface in left_surface:
            return f"surface_contains:{left.candidate_id}:{right.candidate_id}"
        if self._token_sequence_contains(left_tokens, right_tokens):
            return f"token_contains:{left.candidate_id}:{right.candidate_id}"
        if self._token_sequence_contains(right_tokens, left_tokens):
            return f"token_contains:{right.candidate_id}:{left.candidate_id}"
        return None

    def _explicit_partial_relation_type(
        self,
        left: ConceptCandidate,
        right: ConceptCandidate,
    ) -> RelationType | None:
        if (
            left.parent_candidate_id == right.candidate_id
            and left.candidate_relation in self.PARTIAL_RELATION_TYPES
        ):
            return self._candidate_relation_to_similarity(left.candidate_relation)
        if (
            right.parent_candidate_id == left.candidate_id
            and right.candidate_relation in self.PARTIAL_RELATION_TYPES
        ):
            return self._candidate_relation_to_similarity(right.candidate_relation)
        return None

    @staticmethod
    def _candidate_relation_to_similarity(
        candidate_relation: str,
    ) -> RelationType:
        if candidate_relation == "granularity_of":
            return "granularity_candidate"
        if candidate_relation == "subspan_of":
            return "subspan_candidate"
        return "parent_child_candidate"

    @staticmethod
    def _token_sequence_contains(longer: list[str], shorter: list[str]) -> bool:
        if not longer or not shorter or len(shorter) >= len(longer):
            return False
        width = len(shorter)
        return any(
            longer[index : index + width] == shorter
            for index in range(len(longer) - width + 1)
        )

    def _token_overlap(
        self,
        left_tokens: list[str],
        right_tokens: list[str],
    ) -> tuple[float, list[str]]:
        left_set = set(left_tokens)
        right_set = set(right_tokens)
        if not left_set or not right_set:
            return 0.0, []
        shared = sorted(left_set.intersection(right_set))
        union = left_set.union(right_set)
        return len(shared) / len(union), shared

    def _canonical_surface(self, surface: str) -> str:
        canonical = self.normalization_service.normalize_surface(surface, "concept")
        return self._normalized_surface(canonical)

    def _expanded_aliases(self, candidate: ConceptCandidate) -> set[str]:
        values = [candidate.surface, *candidate.aliases]
        cluster = self.normalization_service.get_cluster(candidate.normalization_cluster_id)
        if cluster is not None:
            values.extend([cluster.canonical, *cluster.aliases])
            if cluster.action_canonical:
                values.append(cluster.action_canonical)
            if cluster.result_canonical:
                values.append(cluster.result_canonical)
        return {
            self._normalized_surface(value)
            for value in values
            if self._normalized_surface(value)
        }

    @staticmethod
    def _normalized_surface(surface: str) -> str:
        return NormalizationService._normalize_key(surface)

    @classmethod
    def _is_inflectional_alias_pair(cls, left_surface: str, right_surface: str) -> bool:
        left_base = cls._strip_action_alias_suffix(left_surface)
        right_base = cls._strip_action_alias_suffix(right_surface)
        return bool(left_base) and left_base == right_base

    @classmethod
    def _strip_action_alias_suffix(cls, surface: str) -> str:
        normalized = cls._normalized_surface(surface)
        for suffix in cls.ACTION_ALIAS_SUFFIXES:
            if normalized.endswith(suffix):
                return normalized[: -len(suffix)]
        return normalized

    def _is_granularity_pair(self, left_surface: str, right_surface: str) -> bool:
        left_tokens = self._surface_tokens(left_surface)
        right_tokens = self._surface_tokens(right_surface)
        if not left_tokens or not right_tokens:
            return False
        left_normalized = self._normalized_surface(left_surface)
        right_normalized = self._normalized_surface(right_surface)
        left_is_shorter = (len(left_tokens), len(left_normalized)) <= (
            len(right_tokens),
            len(right_normalized),
        )
        shorter_tokens, longer_tokens = (
            (left_tokens, right_tokens) if left_is_shorter else (right_tokens, left_tokens)
        )
        shorter_surface = left_normalized if left_is_shorter else right_normalized
        if shorter_surface in self.GENERIC_CONTEXT_SURFACES:
            return False
        if len(shorter_tokens) == 1:
            longer_surface = right_normalized if left_is_shorter else left_normalized
            return (
                longer_tokens != shorter_tokens
                and longer_surface.endswith(shorter_surface)
            )
        return False

    def _is_parent_child_pair(self, left_surface: str, right_surface: str) -> bool:
        left_tokens = self._surface_tokens(left_surface)
        right_tokens = self._surface_tokens(right_surface)
        if not left_tokens or not right_tokens:
            return False
        shorter, longer = (
            (left_tokens, right_tokens)
            if len(left_tokens) <= len(right_tokens)
            else (right_tokens, left_tokens)
        )
        if len(shorter) >= len(longer):
            return False
        if longer[: len(shorter)] != shorter:
            return False
        extra_tokens = longer[len(shorter) :]
        return bool(extra_tokens) and all(
            token in self.GENERIC_CONTEXT_SURFACES for token in extra_tokens
        )

    def _review_warning_for_similarity(self, similarity: CandidateSimilarity) -> str | None:
        if similarity.relation_type == "needs_human_review":
            return "high_score_but_merge_risk"
        if similarity.relation_type == "needs_ai_review":
            return "mechanically_related_but_needs_ai_sorting"
        if similarity.relation_type == "related_context_candidate":
            return "contextual_relation_only"
        return None

    def _types_conflict(self, left_type: str, right_type: str) -> bool:
        return (left_type, right_type) in self.ROLE_CONFLICT_TYPES or (
            right_type,
            left_type,
        ) in self.ROLE_CONFLICT_TYPES

    @staticmethod
    def _has_warning_label(
        left: ConceptCandidate,
        right: ConceptCandidate,
        labels: set[str],
    ) -> bool:
        return any(warning.warning_label in labels for warning in [*left.warnings, *right.warnings])

    def _is_short_generic(self, surface: str) -> bool:
        normalized = self._normalized_surface(surface)
        return normalized in self.SHORT_GENERIC_SURFACES or (
            len(normalized) <= 4
            and normalized.isalpha()
            and normalized in self.GENERIC_CONTEXT_SURFACES
        )

    @staticmethod
    def _dedupe(values: Iterable[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))
