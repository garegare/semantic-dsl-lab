from dataclasses import dataclass

from semantic_dsl_lab.models.bootstrap import (
    BootstrapReviewItem,
    CandidateSimilarityGroup,
    ConceptCandidate,
)


@dataclass(frozen=True)
class PendingReviewFilter:
    queue_type: str | None = None
    warning_label: str | None = None
    surface_query: str | None = None

    def is_empty(self) -> bool:
        return not any((self.queue_type, self.warning_label, self.surface_query))

    def describe(self) -> str:
        if self.is_empty():
            return "-"
        parts: list[str] = []
        if self.queue_type:
            parts.append(f"queue_type={self.queue_type}")
        if self.warning_label:
            parts.append(f"warning_label={self.warning_label}")
        if self.surface_query:
            parts.append(f"surface~={self.surface_query}")
        return ", ".join(parts)


def pending_review_queue_type(group: CandidateSimilarityGroup | None) -> str:
    return "group_review" if group is not None else "single_review"


def pending_review_warning_labels(
    item: BootstrapReviewItem,
    candidate: ConceptCandidate | None,
) -> list[str]:
    warnings: list[str] = []
    if candidate is not None:
        warnings.extend(warning.warning_label for warning in candidate.warnings)
    warnings.extend(warning.warning_label for warning in item.warnings)
    return list(dict.fromkeys(warnings))


def matches_pending_review_filter(
    review_filter: PendingReviewFilter,
    *,
    item: BootstrapReviewItem,
    candidate: ConceptCandidate | None,
    group: CandidateSimilarityGroup | None,
) -> bool:
    if review_filter.queue_type:
        if pending_review_queue_type(group) != review_filter.queue_type:
            return False
    if review_filter.warning_label:
        warning_filter = review_filter.warning_label.casefold()
        warning_labels = pending_review_warning_labels(item, candidate)
        if not any(label.casefold() == warning_filter for label in warning_labels):
            return False
    if review_filter.surface_query:
        surface = candidate.surface if candidate is not None else item.source_text
        if review_filter.surface_query.casefold() not in surface.casefold():
            return False
    return True
