import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateInputSimilarity,
    AICandidateManualReviewItem,
    AICandidateReviewInput,
    AICandidateSuggestionBatch,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_validator import (
    AICandidateSuggestionValidator,
)


@dataclass(frozen=True)
class AICandidateSplitCompileArtifacts:
    compiled_payloads: list[dict[str, object]]
    validated_batches: list[AICandidateSuggestionBatch]
    context_review_items: list[AICandidateManualReviewItem]
    suppressed_items: list[AICandidateManualReviewItem]
    product_conflict_items: list[AICandidateManualReviewItem]
    manual_review_items: list[AICandidateManualReviewItem]
    review_queue_summary: dict[str, object]
    summary: dict[str, object]


@dataclass(frozen=True)
class _ResolvedUnit:
    resolution: Literal[
        "deterministic_split",
        "context",
        "suppressed",
        "product_conflict",
        "manual",
    ]
    candidates: list[AICandidateInputCandidate]
    similarities: list[AICandidateInputSimilarity]
    reason_code: str
    message: str


class AICandidateSplitSuggestionCompiler:
    """split queue を deterministic に suggestion 化し、非LLM queue へ振り分ける。"""

    HUB_SURFACE_SET = {
        "github",
        "actions",
        "api",
        "資格情報",
        "ワークフロー",
        "キー",
    }
    CONTEXT_SURFACE_SET = {
        "コード",
        "使用",
        "利用",
        "スクリプト",
        "安全",
        "セキュリティ",
        "github",
        "actions",
    }
    WEAK_WARNING_LABELS = {
        "weak_context_word",
        "generic_surface_role",
        "reference_derived_candidate",
        "subspan_candidate",
        "granularity_candidate",
        "heading_sentence_candidate",
        "long_heading_candidate",
        "weak_standalone_candidate",
    }
    CONTEXT_ROLE_SET = {"context", "tool", "target"}
    STRONG_RELATION_TYPES = {
        "parent_child_candidate",
        "subspan_candidate",
        "granularity_candidate",
    }
    WEAK_RELATION_TYPES = {"related_context_candidate", "needs_human_review"}
    SUFFIX_ROLE_PATTERNS = {
        "workflow": ("workflow", "ワークフロー"),
        "secret": ("secret", "シークレット"),
        "app": (" app", "アプリ"),
        "token": ("token", "トークン"),
        "vault": ("vault",),
        "credential": ("credential", "credentials", "資格情報"),
        "key": (" key", "キー"),
    }
    KNOWN_VENDOR_PREFIXES = {
        "github",
        "azure",
        "hashicorp",
        "microsoft",
        "aws",
        "gcp",
        "google",
        "codespaces",
    }
    VERB_SUFFIXES = (
        "する",
        "した",
        "して",
        "し",
        "したり",
        "してください",
        "してから",
    )
    LOW_CONFIDENCE_THRESHOLD = 0.45
    LARGE_COMPONENT_THRESHOLD = 5

    def __init__(
        self,
        *,
        validator: AICandidateSuggestionValidator | None = None,
    ) -> None:
        self.validator = validator or AICandidateSuggestionValidator()

    def compile(
        self,
        *,
        review_inputs: list[AICandidateReviewInput],
    ) -> AICandidateSplitCompileArtifacts:
        compiled_payloads: list[dict[str, object]] = []
        context_items: list[AICandidateManualReviewItem] = []
        suppressed_items: list[AICandidateManualReviewItem] = []
        product_conflict_items: list[AICandidateManualReviewItem] = []
        manual_items: list[AICandidateManualReviewItem] = []
        representative_reason_counts: Counter[str] = Counter()
        resolution_counts: Counter[str] = Counter()

        for review_input in review_inputs:
            resolved_units = self._resolve_review_input(review_input)
            for unit_index, unit in enumerate(resolved_units, start=1):
                resolution_counts[unit.resolution] += 1
                if unit.resolution == "deterministic_split":
                    payload, representative_reason = self._build_split_payload(
                        review_input=review_input,
                        unit=unit,
                        unit_index=unit_index,
                    )
                    compiled_payloads.append(payload)
                    representative_reason_counts[representative_reason] += 1
                    continue
                item = self._build_review_item(
                    review_input=review_input,
                    unit=unit,
                    unit_index=unit_index,
                )
                if unit.resolution == "context":
                    context_items.append(item)
                elif unit.resolution == "suppressed":
                    suppressed_items.append(item)
                elif unit.resolution == "product_conflict":
                    product_conflict_items.append(item)
                else:
                    manual_items.append(item)

        validated_batches = self.validator.validate_payload(
            compiled_payloads,
            review_inputs=review_inputs,
        )
        summary = self._build_summary(
            review_inputs=review_inputs,
            compiled_payloads=compiled_payloads,
            validated_batches=validated_batches,
            context_items=context_items,
            suppressed_items=suppressed_items,
            product_conflict_items=product_conflict_items,
            manual_items=manual_items,
            representative_reason_counts=representative_reason_counts,
            resolution_counts=resolution_counts,
        )
        return AICandidateSplitCompileArtifacts(
            compiled_payloads=compiled_payloads,
            validated_batches=validated_batches,
            context_review_items=context_items,
            suppressed_items=suppressed_items,
            product_conflict_items=product_conflict_items,
            manual_review_items=manual_items,
            review_queue_summary=self._build_review_queue_summary(
                compiled_payloads=compiled_payloads,
                context_items=context_items,
                suppressed_items=suppressed_items,
                product_conflict_items=product_conflict_items,
                manual_items=manual_items,
            ),
            summary=summary,
        )

    def _resolve_review_input(
        self,
        review_input: AICandidateReviewInput,
    ) -> list[_ResolvedUnit]:
        candidates = list(review_input.candidates)
        similarities = list(review_input.similarities)
        candidate_by_id = {candidate.candidate_id: candidate for candidate in candidates}
        similarity_by_pair = {
            frozenset((item.left_candidate_id, item.right_candidate_id)): item
            for item in similarities
        }
        units: list[_ResolvedUnit] = []

        suppressed_candidates = [
            candidate
            for candidate in candidates
            if self._is_suppressed_candidate(candidate)
        ]
        suppressed_reason_code = (
            "verb_like_fragment"
            if any(
                self._is_verb_like_candidate(candidate)
                for candidate in suppressed_candidates
            )
            else "low_quality_fragment"
        )
        if suppressed_candidates:
            units.append(
                _ResolvedUnit(
                    resolution="suppressed",
                    candidates=suppressed_candidates,
                    similarities=self._similarities_for_candidates(
                        suppressed_candidates,
                        similarity_by_pair=similarity_by_pair,
                    ),
                    reason_code=suppressed_reason_code,
                    message=(
                        "動詞活用形や低品質な断片のため、"
                        "concept review 対象から除外しました。"
                    ),
                )
            )

        context_candidates = [
            candidate
            for candidate in candidates
            if candidate.candidate_id not in {item.candidate_id for item in suppressed_candidates}
            and self._is_context_candidate(candidate)
        ]
        if context_candidates:
            units.append(
                _ResolvedUnit(
                    resolution="context",
                    candidates=context_candidates,
                    similarities=self._similarities_for_candidates(
                        context_candidates,
                        similarity_by_pair=similarity_by_pair,
                    ),
                    reason_code="context_candidate",
                    message=(
                        "概念そのものではなく利用文脈候補のため、"
                        "merge/split 対象から除外しました。"
                    ),
                )
            )

        resolved_candidate_ids = {
            candidate.candidate_id
            for candidate in [*suppressed_candidates, *context_candidates]
        }
        active_candidates = [
            candidate
            for candidate in candidates
            if candidate.candidate_id not in resolved_candidate_ids
        ]
        if not active_candidates:
            return units
        if self._is_product_conflict_group(active_candidates):
            units.append(
                _ResolvedUnit(
                    resolution="product_conflict",
                    candidates=active_candidates,
                    similarities=self._similarities_for_candidates(
                        active_candidates,
                        similarity_by_pair=similarity_by_pair,
                    ),
                    reason_code="vendor_product_conflict",
                    message=(
                        "vendor/product が異なるため、"
                        "自動 split/merge 対象から分離しました。"
                    ),
                )
            )
            return units

        candidate_groups = self._partition_active_candidates(active_candidates, candidate_by_id)
        for group_candidates in candidate_groups:
            group_similarities = self._similarities_for_candidates(
                group_candidates,
                similarity_by_pair=similarity_by_pair,
            )
            if self._is_product_conflict_group(group_candidates):
                units.append(
                    _ResolvedUnit(
                        resolution="product_conflict",
                        candidates=group_candidates,
                        similarities=group_similarities,
                        reason_code="vendor_product_conflict",
                        message=(
                            "vendor/product が異なるため、"
                            "自動 split/merge 対象から分離しました。"
                        ),
                    )
                )
                continue
            representative, _, ambiguous = self._select_representative(group_candidates)
            if representative is None or ambiguous or not representative.suggested_concept_id:
                units.append(
                    _ResolvedUnit(
                        resolution="manual",
                        candidates=group_candidates,
                        similarities=group_similarities,
                        reason_code="ambiguous_representative",
                        message="代表候補の確定が難しいため、人間確認へ回します。",
                    )
                )
                continue
            if self._has_contradictory_evidence(group_candidates):
                units.append(
                    _ResolvedUnit(
                        resolution="manual",
                        candidates=group_candidates,
                        similarities=group_similarities,
                        reason_code="contradictory_evidence",
                        message="evidence が矛盾しているため、人間確認へ回します。",
                    )
                )
                continue
            units.append(
                _ResolvedUnit(
                    resolution="deterministic_split",
                    candidates=group_candidates,
                    similarities=group_similarities,
                    reason_code="deterministic_split_compile",
                    message="representative と separate を機械生成しました。",
                )
            )
        return units

    def _partition_active_candidates(
        self,
        candidates: list[AICandidateInputCandidate],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> list[list[AICandidateInputCandidate]]:
        if len(candidates) <= 1:
            return [candidates]
        groups: dict[str, list[AICandidateInputCandidate]] = defaultdict(list)
        for candidate in candidates:
            groups[self._component_key(candidate, candidate_by_id)].append(candidate)
        parts = [self._sort_candidates(group) for group in groups.values() if group]
        return parts or [candidates]

    def _component_key(
        self,
        candidate: AICandidateInputCandidate,
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> str:
        root_candidate = self._root_candidate(candidate, candidate_by_id)
        vendor = self._vendor_key(root_candidate.surface)
        suffix_family = self._suffix_family(root_candidate.surface)
        normalized_root = self._normalize_surface(root_candidate.surface)
        if len(candidate_by_id) > self.LARGE_COMPONENT_THRESHOLD:
            if vendor and suffix_family:
                return f"{vendor}:{suffix_family}"
            if suffix_family:
                return f"suffix:{suffix_family}:{normalized_root}"
        if vendor and suffix_family:
            return f"{vendor}:{suffix_family}"
        if suffix_family:
            return f"suffix:{suffix_family}"
        return normalized_root

    def _build_split_payload(
        self,
        *,
        review_input: AICandidateReviewInput,
        unit: _ResolvedUnit,
        unit_index: int,
    ) -> tuple[dict[str, object], str]:
        representative, representative_reason, _ = self._select_representative(unit.candidates)
        if representative is None:
            raise ValueError("representative is required for deterministic split payload")
        separate_candidates = [
            candidate
            for candidate in sorted(unit.candidates, key=self._separate_sort_key)
            if candidate.candidate_id != representative.candidate_id
        ]
        payload: dict[str, object] = {
            "batch_id": f"AISB-{review_input.input_id}-{unit_index:03d}",
            "input_id": review_input.input_id,
            "group_id": review_input.group_id,
            "suggestions": [
                {
                    "suggestion_id": f"{review_input.input_id}-S{unit_index:03d}",
                    "suggestion_type": "concept_split",
                    "representative_concept_id": representative.suggested_concept_id,
                    "canonical_name": representative.surface,
                    "type": representative.suggested_type or "entity",
                    "aliases": [],
                    "source_candidate_ids": [
                        candidate.candidate_id for candidate in unit.candidates
                    ],
                    "merge_candidate_ids": [],
                    "merge_candidates": [],
                    "separate_candidate_ids": [
                        candidate.candidate_id for candidate in separate_candidates
                    ],
                    "separate_candidates": [
                        candidate.surface for candidate in separate_candidates
                    ],
                    "raw_review_notes": [],
                    "review_notes": self._split_review_notes(
                        representative=representative,
                        separate_candidates=separate_candidates,
                    ),
                    "evidence": [
                        "deterministic_split_compile",
                        f"representative_selection:{representative_reason}",
                    ],
                    "confidence": self._confidence(
                        candidates=unit.candidates,
                        similarities=unit.similarities,
                    ),
                    "status": "needs_review",
                }
            ],
        }
        return payload, representative_reason

    def _build_review_item(
        self,
        *,
        review_input: AICandidateReviewInput,
        unit: _ResolvedUnit,
        unit_index: int,
    ) -> AICandidateManualReviewItem:
        queue_type = self._resolution_to_queue_type(unit.resolution)
        return AICandidateManualReviewItem(
            review_item_id=f"{review_input.input_id}-{queue_type.upper()}-{unit_index:03d}",
            group_id=review_input.group_id,
            candidate_ids=[candidate.candidate_id for candidate in unit.candidates],
            candidates=unit.candidates,
            similarities=unit.similarities,
            context_hints=list(review_input.context_hints),
            queue_type=queue_type,
            queue_reason=unit.reason_code,
            queue_notes=[unit.message],
            source_summary=review_input.source_summary,
            reason_code=unit.reason_code,
            reason_message=unit.message,
            suggested_types=self._dedupe(
                candidate.suggested_type or "" for candidate in unit.candidates
            ),
            relation_types=self._dedupe(
                similarity.relation_type for similarity in unit.similarities
            ),
            max_review_priority=max(
                (candidate.review_priority or 0) for candidate in unit.candidates
            ),
        )

    def _select_representative(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> tuple[AICandidateInputCandidate | None, str, bool]:
        if not candidates:
            return None, "no_candidates", True
        parent_reference_counts = Counter(
            candidate.parent_candidate_id
            for candidate in candidates
            if candidate.parent_candidate_id
        )
        ranked = sorted(
            candidates,
            key=lambda candidate: self._representative_sort_key(
                candidate,
                parent_reference_counts=parent_reference_counts,
            ),
            reverse=True,
        )
        representative = ranked[0]
        ambiguous = len(ranked) > 1 and self._representative_sort_key(
            ranked[0], parent_reference_counts=parent_reference_counts
        ) == self._representative_sort_key(
            ranked[1], parent_reference_counts=parent_reference_counts
        )
        return (
            representative,
            self._representative_reason(
                representative,
                parent_reference_counts=parent_reference_counts,
            ),
            ambiguous,
        )

    def _representative_sort_key(
        self,
        candidate: AICandidateInputCandidate,
        *,
        parent_reference_counts: Counter[str],
    ) -> tuple[int, int, int, int, int, int, int, int]:
        surface = candidate.surface.strip()
        return (
            int(parent_reference_counts.get(candidate.candidate_id, 0) > 0),
            int(candidate.candidate_relation is None),
            -len(candidate.warnings),
            int(not self._has_risky_warning(candidate)),
            int(candidate.review_priority or 0),
            int(round((candidate.confidence or 0.0) * 1000)),
            int(self._surface_specificity_score(surface)),
            len(surface),
        )

    def _representative_reason(
        self,
        candidate: AICandidateInputCandidate,
        *,
        parent_reference_counts: Counter[str],
    ) -> str:
        if parent_reference_counts.get(candidate.candidate_id, 0) > 0:
            return "parent_reference"
        if candidate.candidate_relation is None:
            return "no_candidate_relation"
        if len(candidate.warnings) == 0:
            return "fewer_warnings"
        if not self._has_risky_warning(candidate):
            return "safer_candidate"
        if (candidate.review_priority or 0) > 0:
            return "review_priority"
        if (candidate.confidence or 0.0) > 0.0:
            return "confidence"
        if self._surface_specificity_score(candidate.surface) > 0:
            return "surface_specificity"
        return "longer_surface"

    def _split_review_notes(
        self,
        *,
        representative: AICandidateInputCandidate,
        separate_candidates: list[AICandidateInputCandidate],
    ) -> list[str]:
        notes = [f"代表候補は {representative.surface} です。"]
        if separate_candidates:
            surfaces = "、".join(candidate.surface for candidate in separate_candidates)
            notes.append(
                f"{surfaces} は subspan/granularity/parent-child 候補のため、"
                "merge ではなく separate として扱います。"
            )
        return notes

    def _confidence(
        self,
        *,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
    ) -> float:
        candidate_count = len(candidates)
        strong_edge_count = sum(
            1
            for similarity in similarities
            if similarity.relation_type in self.STRONG_RELATION_TYPES
        )
        weak_like_count = sum(
            1
            for candidate in candidates
            if self._is_context_candidate(candidate) or self._has_risky_warning(candidate)
        )
        if candidate_count <= 4 and strong_edge_count >= max(1, candidate_count - 1):
            base = 0.86
        elif candidate_count >= 5:
            base = 0.75
        else:
            base = 0.8
        if weak_like_count > 0:
            base -= 0.12
        return max(0.5, min(0.9, round(base, 3)))

    def _build_summary(
        self,
        *,
        review_inputs: list[AICandidateReviewInput],
        compiled_payloads: list[dict[str, object]],
        validated_batches: list[AICandidateSuggestionBatch],
        context_items: list[AICandidateManualReviewItem],
        suppressed_items: list[AICandidateManualReviewItem],
        product_conflict_items: list[AICandidateManualReviewItem],
        manual_items: list[AICandidateManualReviewItem],
        representative_reason_counts: Counter[str],
        resolution_counts: Counter[str],
    ) -> dict[str, object]:
        suggestions = [
            suggestion
            for payload in compiled_payloads
            for suggestion in _payload_suggestions(payload)
        ]
        return {
            "split_inputs": len(review_inputs),
            "compiled_batches": len(compiled_payloads),
            "concept_split_suggestions": sum(
                1
                for suggestion in suggestions
                if suggestion.get("suggestion_type") == "concept_split"
            ),
            "needs_human_review_suggestions": sum(
                1
                for suggestion in suggestions
                if suggestion.get("suggestion_type") == "needs_human_review"
            ),
            "suppressed_items": len(suppressed_items),
            "context_items": len(context_items),
            "product_conflict_items": len(product_conflict_items),
            "manual_items": len(manual_items),
            "validation_valid_batches": sum(
                1 for item in validated_batches if item.status == "valid"
            ),
            "validation_partial_batches": sum(
                1 for item in validated_batches if item.status == "partial"
            ),
            "validation_invalid_batches": sum(
                1 for item in validated_batches if item.status == "invalid"
            ),
            "representative_selection_reason_counts": dict(
                sorted(representative_reason_counts.items())
            ),
            "non_llm_resolution_counts": {
                "deterministic_split": resolution_counts.get("deterministic_split", 0),
                "suppressed": resolution_counts.get("suppressed", 0),
                "context": resolution_counts.get("context", 0),
                "product_conflict": resolution_counts.get("product_conflict", 0),
                "manual": resolution_counts.get("manual", 0),
            },
        }

    def _build_review_queue_summary(
        self,
        *,
        compiled_payloads: list[dict[str, object]],
        context_items: list[AICandidateManualReviewItem],
        suppressed_items: list[AICandidateManualReviewItem],
        product_conflict_items: list[AICandidateManualReviewItem],
        manual_items: list[AICandidateManualReviewItem],
    ) -> dict[str, object]:
        return {
            "split_suggestions": len(compiled_payloads),
            "context_items": len(context_items),
            "suppressed_items": len(suppressed_items),
            "product_conflict_items": len(product_conflict_items),
            "manual_items": len(manual_items),
            "context_candidates": sum(len(item.candidates) for item in context_items),
            "suppressed_candidates": sum(len(item.candidates) for item in suppressed_items),
            "product_conflict_candidates": sum(
                len(item.candidates) for item in product_conflict_items
            ),
            "manual_candidates": sum(len(item.candidates) for item in manual_items),
        }

    def _is_suppressed_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        return self._is_verb_like_candidate(candidate) or self._is_low_quality_candidate(candidate)

    def _is_verb_like_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        if candidate.suggested_type == "action":
            return True
        surface = candidate.surface.strip()
        return surface.endswith(self.VERB_SUFFIXES)

    def _is_low_quality_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        warning_set = set(candidate.warnings)
        if "heading_sentence_candidate" in warning_set or "long_heading_candidate" in warning_set:
            return True
        if "weak_standalone_candidate" in warning_set:
            return True
        if (
            candidate.confidence is not None
            and candidate.confidence < self.LOW_CONFIDENCE_THRESHOLD
            and not candidate.roles
            and not candidate.parent_candidate_id
            and candidate.candidate_relation is None
        ):
            return True
        if (
            not candidate.roles
            and not candidate.evidence_texts
            and "reference_derived_candidate" in warning_set
            and not candidate.parent_candidate_id
        ):
            return True
        return False

    def _is_context_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        normalized = self._normalize_surface(candidate.surface)
        warning_set = set(candidate.warnings)
        role_set = set(candidate.roles)
        return bool(
            role_set & self.CONTEXT_ROLE_SET
            or "weak_context_word" in warning_set
            or candidate.candidate_relation == "related_context_candidate"
            or normalized in self.CONTEXT_SURFACE_SET
            or normalized in self.HUB_SURFACE_SET
        )

    def _is_product_conflict_group(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> bool:
        if len(candidates) < 2:
            return False
        vendor_groups = {
            self._vendor_key(candidate.surface)
            for candidate in candidates
            if self._vendor_key(candidate.surface)
        }
        if len(vendor_groups) < 2:
            return False
        suffix_groups = {
            self._suffix_family(candidate.surface)
            for candidate in candidates
            if self._suffix_family(candidate.surface)
        }
        return len(suffix_groups) == 1 and bool(suffix_groups)

    def _has_contradictory_evidence(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> bool:
        suggested_types = {
            candidate.suggested_type
            for candidate in candidates
            if candidate.suggested_type
        }
        return len(suggested_types) > 1

    def _root_candidate(
        self,
        candidate: AICandidateInputCandidate,
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> AICandidateInputCandidate:
        current = candidate
        seen: set[str] = set()
        while current.parent_candidate_id and current.parent_candidate_id in candidate_by_id:
            if current.parent_candidate_id in seen:
                break
            seen.add(current.parent_candidate_id)
            current = candidate_by_id[current.parent_candidate_id]
        return current

    def _similarities_for_candidates(
        self,
        candidates: list[AICandidateInputCandidate],
        *,
        similarity_by_pair: dict[frozenset[str], AICandidateInputSimilarity],
    ) -> list[AICandidateInputSimilarity]:
        candidate_ids = {candidate.candidate_id for candidate in candidates}
        return [
            similarity
            for pair_key, similarity in similarity_by_pair.items()
            if pair_key <= candidate_ids
        ]

    def _sort_candidates(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> list[AICandidateInputCandidate]:
        return sorted(
            candidates,
            key=lambda candidate: (
                -(candidate.review_priority or 0),
                -(candidate.confidence or 0.0),
                -len(candidate.surface),
                candidate.candidate_id,
            ),
        )

    def _separate_sort_key(
        self,
        candidate: AICandidateInputCandidate,
    ) -> tuple[int, int, int, str]:
        relation_rank = {
            "granularity_of": 0,
            "subspan_of": 0,
            "part_of": 1,
        }.get(candidate.candidate_relation or "", 2)
        return (
            relation_rank,
            len(candidate.warnings),
            len(candidate.surface),
            candidate.candidate_id,
        )

    def _has_risky_warning(self, candidate: AICandidateInputCandidate) -> bool:
        return bool(set(candidate.warnings) & self.WEAK_WARNING_LABELS)

    def _surface_specificity_score(self, surface: str) -> int:
        stripped = surface.strip()
        if len(stripped) <= 3:
            return -1
        token_count = len(stripped.split())
        return max(token_count, len(stripped) // 6)

    def _vendor_key(self, surface: str) -> str | None:
        normalized = self._normalize_surface(surface)
        tokens = normalized.split()
        if not tokens:
            return None
        if tokens[0] in self.KNOWN_VENDOR_PREFIXES:
            return tokens[0]
        return None

    def _suffix_family(self, surface: str) -> str | None:
        normalized = self._normalize_surface(surface)
        for family, patterns in self.SUFFIX_ROLE_PATTERNS.items():
            if any(
                normalized.endswith(pattern) or f" {pattern}" in normalized
                for pattern in patterns
            ):
                return family
        return None

    def _normalize_surface(self, surface: str) -> str:
        return re.sub(r"\s+", " ", surface.strip().lower())

    def _resolution_to_queue_type(
        self,
        resolution: str,
    ) -> Literal["context", "manual", "suppressed", "product_conflict"]:
        if resolution == "context":
            return "context"
        if resolution == "suppressed":
            return "suppressed"
        if resolution == "product_conflict":
            return "product_conflict"
        return "manual"

    @staticmethod
    def _dedupe(values: Iterable[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for value in values:
            text = str(value).strip()
            if not text or text in seen:
                continue
            seen.add(text)
            result.append(text)
        return result


def _payload_suggestions(payload: dict[str, object]) -> list[dict[str, object]]:
    suggestions = payload.get("suggestions")
    if not isinstance(suggestions, list):
        return []
    return [item for item in suggestions if isinstance(item, dict)]
