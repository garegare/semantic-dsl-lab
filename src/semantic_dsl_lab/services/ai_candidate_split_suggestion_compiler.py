import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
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
    summary: dict[str, object]


class AICandidateSplitSuggestionCompiler:
    """split queue を deterministic に suggestion 化する。"""

    HUMAN_REVIEW_THRESHOLD = 6
    WEAK_WARNING_LABELS = {
        "weak_context_word",
        "generic_surface_role",
        "reference_derived_candidate",
        "subspan_candidate",
        "granularity_candidate",
    }
    CONTEXT_ROLE_SET = {"context", "tool", "target"}
    STRONG_RELATION_TYPES = {
        "parent_child_candidate",
        "subspan_candidate",
        "granularity_candidate",
    }
    WEAK_RELATION_TYPES = {"related_context_candidate", "needs_human_review"}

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
        representative_reason_counts: Counter[str] = Counter()
        human_review_reason_counts: Counter[str] = Counter()

        for review_input in review_inputs:
            payload, representative_reason, human_review_reason = self._compile_input(
                review_input
            )
            compiled_payloads.append(payload)
            representative_reason_counts[representative_reason] += 1
            if human_review_reason is not None:
                human_review_reason_counts[human_review_reason] += 1

        validated_batches = self.validator.validate_payload(
            compiled_payloads,
            review_inputs=review_inputs,
        )
        summary = self._build_summary(
            review_inputs=review_inputs,
            compiled_payloads=compiled_payloads,
            validated_batches=validated_batches,
            representative_reason_counts=representative_reason_counts,
            human_review_reason_counts=human_review_reason_counts,
        )
        return AICandidateSplitCompileArtifacts(
            compiled_payloads=compiled_payloads,
            validated_batches=validated_batches,
            summary=summary,
        )

    def _compile_input(
        self,
        review_input: AICandidateReviewInput,
    ) -> tuple[dict[str, object], str, str | None]:
        candidates = list(review_input.candidates)
        representative, representative_reason, ambiguous = self._select_representative(
            candidates
        )
        human_review_reason = self._needs_human_review_reason(
            review_input,
            representative=representative,
            ambiguous=ambiguous,
        )
        suggestion_type: Literal["concept_split", "needs_human_review"]
        if human_review_reason is None:
            suggestion_type = "concept_split"
        else:
            suggestion_type = "needs_human_review"
        separate_candidates = [
            candidate
            for candidate in candidates
            if representative is None or candidate.candidate_id != representative.candidate_id
        ]
        payload: dict[str, object] = {
            "batch_id": f"AISB-{review_input.input_id}",
            "input_id": review_input.input_id,
            "group_id": review_input.group_id,
            "suggestions": [
                self._build_suggestion_payload(
                    review_input=review_input,
                    representative=representative,
                    separate_candidates=separate_candidates,
                    representative_reason=representative_reason,
                    suggestion_type=suggestion_type,
                    human_review_reason=human_review_reason,
                )
            ],
        }
        return payload, representative_reason, human_review_reason

    def _build_suggestion_payload(
        self,
        *,
        review_input: AICandidateReviewInput,
        representative: AICandidateInputCandidate | None,
        separate_candidates: list[AICandidateInputCandidate],
        representative_reason: str,
        suggestion_type: Literal["concept_split", "needs_human_review"],
        human_review_reason: str | None,
    ) -> dict[str, object]:
        representative = representative or self._fallback_representative(review_input.candidates)
        representative_concept_id = (
            representative.suggested_concept_id
            if representative is not None and representative.suggested_concept_id
            else f"C_AUTO_{_slugify(review_input.input_id)}"
        )
        canonical_name = (
            representative.surface
            if representative is not None
            else review_input.input_id
        )
        separate_surfaces = [candidate.surface for candidate in separate_candidates]
        source_candidate_ids = [
            candidate.candidate_id
            for candidate in review_input.candidates
            if candidate.candidate_id
        ]
        review_notes = [f"代表候補は {canonical_name} です。"]
        if separate_surfaces:
            note_target = "、".join(separate_surfaces)
            note_label = self._separate_note_label(separate_candidates)
            review_notes.append(
                f"{note_target} は {note_label} 候補のため、"
                "merge ではなく separate として扱います。"
            )
        if human_review_reason is not None:
            review_notes.append(self._human_review_note(human_review_reason))
        elif representative_reason == "missing_suggested_concept_id":
            review_notes.append(
                "代表候補の concept id が不足しているため、人間確認が必要です。"
            )
        confidence = self._confidence(
            review_input,
            representative=representative,
            suggestion_type=suggestion_type,
            human_review_reason=human_review_reason,
        )
        return {
            "suggestion_id": f"{review_input.input_id}-S001",
            "suggestion_type": suggestion_type,
            "representative_concept_id": representative_concept_id,
            "canonical_name": canonical_name,
            "type": (
                representative.suggested_type
                if representative is not None and representative.suggested_type
                else "entity"
            ),
            "aliases": [],
            "source_candidate_ids": source_candidate_ids,
            "merge_candidate_ids": [],
            "merge_candidates": [],
            "separate_candidate_ids": [
                candidate.candidate_id for candidate in separate_candidates
            ],
            "separate_candidates": separate_surfaces,
            "raw_review_notes": [],
            "review_notes": review_notes,
            "evidence": [
                "deterministic_split_compile",
                f"representative_selection:{representative_reason}",
            ],
            "confidence": confidence,
            "status": "needs_review",
        }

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
            ranked[0],
            parent_reference_counts=parent_reference_counts,
        ) == self._representative_sort_key(
            ranked[1],
            parent_reference_counts=parent_reference_counts,
        )
        reason = self._representative_reason(
            representative,
            parent_reference_counts=parent_reference_counts,
        )
        return representative, reason, ambiguous

    def _representative_sort_key(
        self,
        candidate: AICandidateInputCandidate,
        *,
        parent_reference_counts: Counter[str],
    ) -> tuple[int, int, int, int, int, float, int, int]:
        surface = candidate.surface.strip()
        return (
            int(parent_reference_counts.get(candidate.candidate_id, 0) > 0),
            int(candidate.candidate_relation is None),
            -len(candidate.warnings),
            -self._risky_warning_count(candidate),
            int(not self._is_context_or_weak_candidate(candidate)),
            float(candidate.review_priority or 0),
            int(round((candidate.confidence or 0.0) * 1000)),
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
        if not self._is_context_or_weak_candidate(candidate):
            return "safer_candidate"
        if (candidate.review_priority or 0) > 0:
            return "review_priority"
        if (candidate.confidence or 0.0) > 0.0:
            return "confidence"
        if not self._is_short_surface(candidate.surface):
            return "surface_specificity"
        if candidate.suggested_concept_id:
            return "longer_surface"
        return "missing_suggested_concept_id"

    def _needs_human_review_reason(
        self,
        review_input: AICandidateReviewInput,
        *,
        representative: AICandidateInputCandidate | None,
        ambiguous: bool,
    ) -> str | None:
        candidates = review_input.candidates
        if not candidates:
            return "empty_source_candidates"
        if len(candidates) >= self.HUMAN_REVIEW_THRESHOLD:
            return "too_many_candidates"
        if representative is None:
            return "ambiguous_representative"
        if self._contains_verb_like_candidate(candidates):
            return "verb_like_candidate"
        suggested_types = {
            candidate.suggested_type
            for candidate in candidates
            if candidate.suggested_type
        }
        if len(suggested_types) > 1:
            return "mixed_candidate_types"
        if not representative.suggested_concept_id:
            return "missing_suggested_concept_id"
        if ambiguous:
            return "ambiguous_representative"
        if self._context_heavy(review_input):
            return "context_heavy_component"
        return None

    def _contains_verb_like_candidate(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> bool:
        for candidate in candidates:
            if candidate.suggested_type == "action":
                return True
            surface = candidate.surface.strip()
            if surface.endswith(("する", "した", "して", "し", "される", "したり")):
                return True
        return False

    def _context_heavy(self, review_input: AICandidateReviewInput) -> bool:
        candidates = review_input.candidates
        context_like_count = sum(
            1 for candidate in candidates if self._is_context_or_weak_candidate(candidate)
        )
        weak_edge_count = sum(
            1
            for similarity in review_input.similarities
            if similarity.relation_type in self.WEAK_RELATION_TYPES
        )
        strong_edge_count = sum(
            1
            for similarity in review_input.similarities
            if similarity.relation_type in self.STRONG_RELATION_TYPES
        )
        return (
            context_like_count == len(candidates)
            or (weak_edge_count >= len(candidates) and strong_edge_count == 0)
        )

    def _confidence(
        self,
        review_input: AICandidateReviewInput,
        *,
        representative: AICandidateInputCandidate | None,
        suggestion_type: Literal["concept_split", "needs_human_review"],
        human_review_reason: str | None,
    ) -> float:
        if representative is None:
            return 0.4
        strong_edge_count = sum(
            1
            for similarity in review_input.similarities
            if similarity.relation_type in self.STRONG_RELATION_TYPES
        )
        weak_edge_count = sum(
            1
            for similarity in review_input.similarities
            if similarity.relation_type in self.WEAK_RELATION_TYPES
        )
        context_like_count = sum(
            1
            for candidate in review_input.candidates
            if self._is_context_or_weak_candidate(candidate)
        )
        candidate_count = len(review_input.candidates)
        if suggestion_type == "needs_human_review":
            base = 0.55
        elif candidate_count <= 4 and strong_edge_count >= max(1, candidate_count - 1):
            base = 0.85
        else:
            base = 0.72
        if candidate_count >= 5:
            base -= 0.1
        if weak_edge_count > 0 or context_like_count > 0:
            base -= 0.1
        if human_review_reason == "ambiguous_representative":
            base -= 0.1
        return max(0.4, min(0.9, round(base, 3)))

    def _separate_note_label(
        self,
        separate_candidates: list[AICandidateInputCandidate],
    ) -> str:
        if any(self._is_context_or_weak_candidate(candidate) for candidate in separate_candidates):
            return "subspan/granularity/parent-child または context/weak"
        return "subspan/granularity/parent-child"

    def _human_review_note(self, reason: str) -> str:
        notes = {
            "too_many_candidates": "候補数が多く代表選択が不安定なため、人間確認が必要です。",
            "ambiguous_representative": (
                "代表候補の優先順位が近く、機械選択が不安定なため"
                "人間確認が必要です。"
            ),
            "context_heavy_component": "文脈語や弱い候補が主成分のため、人間確認が必要です。",
            "verb_like_candidate": "動詞活用形候補が含まれるため、人間確認が必要です。",
            "mixed_candidate_types": "candidate type が混在しているため、人間確認が必要です。",
            "missing_suggested_concept_id": (
                "代表候補の concept id が不足しているため、"
                "人間確認が必要です。"
            ),
            "empty_source_candidates": "source_candidate_ids が空のため、人間確認が必要です。",
        }
        return notes.get(reason, "代表候補の確定が難しいため、人間確認が必要です。")

    def _build_summary(
        self,
        *,
        review_inputs: list[AICandidateReviewInput],
        compiled_payloads: list[dict[str, object]],
        validated_batches: list[AICandidateSuggestionBatch],
        representative_reason_counts: Counter[str],
        human_review_reason_counts: Counter[str],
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
            "needs_human_review_reason_counts": dict(
                sorted(human_review_reason_counts.items())
            ),
        }

    def _fallback_representative(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> AICandidateInputCandidate | None:
        return candidates[0] if candidates else None

    def _risky_warning_count(self, candidate: AICandidateInputCandidate) -> int:
        return sum(
            1 for warning in candidate.warnings if warning in self.WEAK_WARNING_LABELS
        )

    def _is_context_or_weak_candidate(
        self,
        candidate: AICandidateInputCandidate,
    ) -> bool:
        warning_set = set(candidate.warnings)
        role_set = set(candidate.roles)
        return bool(
            warning_set & self.WEAK_WARNING_LABELS
            or role_set & self.CONTEXT_ROLE_SET
        )

    @staticmethod
    def _is_short_surface(surface: str) -> bool:
        stripped = surface.strip()
        return len(stripped) <= 4 and " " not in stripped


def _payload_suggestions(payload: dict[str, object]) -> list[dict[str, object]]:
    suggestions = payload.get("suggestions")
    if not isinstance(suggestions, list):
        return []
    return [item for item in suggestions if isinstance(item, dict)]


def _slugify(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_") or "AUTO"
