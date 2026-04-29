from collections.abc import Iterable
from itertools import combinations

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateInputSimilarity,
    AICandidateReviewInput,
    BootstrapReviewItem,
    CandidateSimilarity,
    CandidateSimilarityGroup,
    ConceptCandidate,
)


class AICandidateReviewInputBuilder:
    """bootstrap 候補から AI整理案用の入力 JSON を組み立てる。"""

    TASK = (
        "以下の候補を整理し、同じ概念としてまとめてよい候補、別概念として分けるべき候補、"
        "代表concept_id案、代表名、type、aliases、確認メモをJSONで返してください。"
        "候補を自動承認しないでください。"
    )

    def __init__(
        self,
        *,
        max_candidates_per_input: int = 10,
        max_evidence_text_length: int = 120,
    ) -> None:
        self.max_candidates_per_input = max(1, max_candidates_per_input)
        self.max_evidence_text_length = max(20, max_evidence_text_length)

    def build_inputs(
        self,
        *,
        concept_candidates: list[ConceptCandidate],
        review_items: list[BootstrapReviewItem],
        similarities: list[CandidateSimilarity],
        similarity_groups: list[CandidateSimilarityGroup],
        max_inputs: int | None = None,
    ) -> list[AICandidateReviewInput]:
        candidate_by_id = {candidate.candidate_id: candidate for candidate in concept_candidates}
        review_item_by_candidate_id = {
            item.candidate_id: item for item in review_items if item.candidate_type == "concept"
        }
        similarities_by_candidate_id = self._similarities_by_candidate_id(similarities)
        assigned: set[str] = set()
        inputs: list[AICandidateReviewInput] = []

        for group in sorted(
            similarity_groups,
            key=lambda item: self._group_priority(
                item,
                candidate_by_id,
                review_item_by_candidate_id,
            ),
            reverse=True,
        ):
            candidate_ids = self._expand_group_candidate_ids(
                group=group,
                candidate_by_id=candidate_by_id,
            )
            batches = self._partition_candidate_ids(
                candidate_ids=candidate_ids,
                candidate_by_id=candidate_by_id,
            )
            for batch_index, batch_candidate_ids in enumerate(batches, start=1):
                inputs.append(
                    self._build_input(
                        input_id=f"AIRI-{len(inputs) + 1:03d}",
                        group_id=(
                            group.group_id
                            if len(batches) == 1
                            else f"{group.group_id}-{batch_index}"
                        ),
                        candidate_ids=batch_candidate_ids,
                        candidate_by_id=candidate_by_id,
                        review_item_by_candidate_id=review_item_by_candidate_id,
                        similarities_by_candidate_id=similarities_by_candidate_id,
                    )
                )
                assigned.update(batch_candidate_ids)
                if max_inputs is not None and len(inputs) >= max_inputs:
                    return inputs

        ungrouped = [
            candidate
            for candidate in sorted(
                concept_candidates,
                key=lambda item: (
                    review_item_by_candidate_id[item.candidate_id].review_priority
                    if item.candidate_id in review_item_by_candidate_id
                    else item.review_priority,
                    item.confidence,
                    item.occurrence_count,
                ),
                reverse=True,
            )
            if candidate.candidate_id not in assigned
        ]
        for batch_candidate_ids in self._build_ungrouped_batches(
            ungrouped,
            assigned,
            candidate_by_id,
        ):
            inputs.append(
                self._build_input(
                    input_id=f"AIRI-{len(inputs) + 1:03d}",
                    group_id=None,
                    candidate_ids=batch_candidate_ids,
                    candidate_by_id=candidate_by_id,
                    review_item_by_candidate_id=review_item_by_candidate_id,
                    similarities_by_candidate_id=similarities_by_candidate_id,
                )
            )
            assigned.update(batch_candidate_ids)
            if max_inputs is not None and len(inputs) >= max_inputs:
                break
        return inputs

    def _build_ungrouped_batches(
        self,
        candidates: list[ConceptCandidate],
        assigned: set[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[list[str]]:
        candidate_ids = [
            candidate.candidate_id
            for candidate in candidates
            if candidate.candidate_id not in assigned
        ]
        return self._partition_candidate_ids(
            candidate_ids=candidate_ids,
            candidate_by_id=candidate_by_id,
        )

    def _build_input(
        self,
        *,
        input_id: str,
        group_id: str | None,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
        review_item_by_candidate_id: dict[str, BootstrapReviewItem],
        similarities_by_candidate_id: dict[frozenset[str], CandidateSimilarity],
    ) -> AICandidateReviewInput:
        candidates = [candidate_by_id[candidate_id] for candidate_id in candidate_ids]
        return AICandidateReviewInput(
            input_id=input_id,
            group_id=group_id,
            task=self.TASK,
            candidates=[
                self._to_input_candidate(
                    candidate,
                    review_item_by_candidate_id.get(candidate.candidate_id),
                )
                for candidate in candidates
            ],
            similarities=self._collect_input_similarities(
                candidate_ids=candidate_ids,
                similarities_by_candidate_id=similarities_by_candidate_id,
            ),
            source_summary=self._build_source_summary(
                candidates,
                candidate_by_id=candidate_by_id,
            ),
        )

    def _to_input_candidate(
        self,
        candidate: ConceptCandidate,
        review_item: BootstrapReviewItem | None,
    ) -> AICandidateInputCandidate:
        return AICandidateInputCandidate(
            candidate_id=candidate.candidate_id,
            surface=candidate.surface,
            suggested_concept_id=candidate.suggested_concept_id,
            suggested_type=candidate.suggested_type,
            aliases=candidate.aliases[:10],
            roles=list(candidate.roles),
            review_priority=(
                review_item.review_priority
                if review_item is not None
                else candidate.review_priority
            ),
            parent_candidate_id=candidate.parent_candidate_id,
            candidate_relation=candidate.candidate_relation,
            warnings=self._warning_labels(candidate, review_item),
            evidence_texts=self._compress_evidence_texts(candidate.evidence),
            source_fragment_ids=list(candidate.source_fragment_ids),
            heading_paths=[path for path in candidate.heading_paths if path],
        )

    def _build_source_summary(
        self,
        candidates: list[ConceptCandidate],
        *,
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> str | None:
        heading_labels = self._dedupe(
            " > ".join(path)
            for candidate in candidates
            for path in candidate.heading_paths
            if path
        )
        fragment_ids = self._dedupe(
            fragment_id
            for candidate in candidates
            for fragment_id in candidate.source_fragment_ids
            if fragment_id
        )
        parts: list[str] = []
        if heading_labels:
            parts.append("見出し: " + " / ".join(heading_labels[:3]))
        if fragment_ids:
            parts.append("fragment: " + ", ".join(fragment_ids[:5]))
        parent_summaries = self._dedupe(
            self._parent_summary(
                parent_candidate_id=candidate.parent_candidate_id,
                candidate_by_id=candidate_by_id,
            )
            for candidate in candidates
            if candidate.parent_candidate_id
        )
        if parent_summaries:
            parts.append("parents: " + " / ".join(parent_summaries[:3]))
        return " | ".join(parts) if parts else None

    def _parent_summary(
        self,
        *,
        parent_candidate_id: str | None,
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> str:
        if not parent_candidate_id:
            return ""
        parent_candidate = candidate_by_id.get(parent_candidate_id)
        if parent_candidate is None:
            return parent_candidate_id
        parent_evidence = self._compress_evidence_texts(parent_candidate.evidence)
        summary = f"{parent_candidate.candidate_id} {parent_candidate.surface}"
        if parent_evidence:
            summary += f" ({parent_evidence[0]})"
        return summary

    def _collect_input_similarities(
        self,
        *,
        candidate_ids: list[str],
        similarities_by_candidate_id: dict[frozenset[str], CandidateSimilarity],
    ) -> list[AICandidateInputSimilarity]:
        items: list[AICandidateInputSimilarity] = []
        for left_id, right_id in combinations(candidate_ids, 2):
            pair_key = frozenset((left_id, right_id))
            similarity = similarities_by_candidate_id.get(pair_key)
            if similarity is None:
                continue
            items.append(
                AICandidateInputSimilarity(
                    left_candidate_id=similarity.left_candidate_id,
                    right_candidate_id=similarity.right_candidate_id,
                    relation_type=similarity.relation_type,
                    score=similarity.score,
                    reasons=similarity.reasons[:5],
                )
            )
        return items

    def _expand_group_candidate_ids(
        self,
        *,
        group: CandidateSimilarityGroup,
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[str]:
        candidate_ids: list[str] = []
        for candidate_id in group.candidate_ids:
            for related_candidate_id in self._expand_with_parent_child(
                candidate_id,
                candidate_by_id,
            ):
                if (
                    related_candidate_id in candidate_by_id
                    and related_candidate_id not in candidate_ids
                ):
                    candidate_ids.append(related_candidate_id)
        return self._sort_candidate_ids(candidate_ids, candidate_by_id)

    def _partition_candidate_ids(
        self,
        *,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[list[str]]:
        if not candidate_ids:
            return []
        components = self._parent_child_components(candidate_ids, candidate_by_id)
        batches: list[list[str]] = []
        current: list[str] = []
        for component in components:
            if len(component) > self.max_candidates_per_input:
                if current:
                    batches.append(self._sort_candidate_ids(current, candidate_by_id))
                    current = []
                batches.extend(
                    self._split_oversized_component(
                        component=component,
                        candidate_by_id=candidate_by_id,
                    )
                )
                continue
            if current and len(current) + len(component) > self.max_candidates_per_input:
                batches.append(self._sort_candidate_ids(current, candidate_by_id))
                current = []
            current.extend(component)
            if len(current) >= self.max_candidates_per_input:
                batches.append(self._sort_candidate_ids(current, candidate_by_id))
                current = []
        if current:
            batches.append(self._sort_candidate_ids(current, candidate_by_id))
        return batches

    def _split_oversized_component(
        self,
        *,
        component: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[list[str]]:
        sorted_component = self._sort_candidate_ids(component, candidate_by_id)
        return [
            sorted_component[index : index + self.max_candidates_per_input]
            for index in range(0, len(sorted_component), self.max_candidates_per_input)
        ]

    def _parent_child_components(
        self,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[list[str]]:
        remaining = set(candidate_ids)
        components: list[list[str]] = []
        while remaining:
            start = next(iter(remaining))
            stack = [start]
            component: list[str] = []
            while stack:
                current = stack.pop()
                if current not in remaining:
                    continue
                remaining.remove(current)
                component.append(current)
                stack.extend(
                    neighbor
                    for neighbor in self._expand_with_parent_child(current, candidate_by_id)
                    if neighbor in remaining
                )
            components.append(self._sort_candidate_ids(component, candidate_by_id))
        return sorted(components, key=len, reverse=True)

    @staticmethod
    def _expand_with_parent_child(
        candidate_id: str,
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[str]:
        candidate = candidate_by_id.get(candidate_id)
        if candidate is None:
            return []
        related = [candidate_id]
        if candidate.parent_candidate_id:
            related.append(candidate.parent_candidate_id)
        related.extend(
            other.candidate_id
            for other in candidate_by_id.values()
            if other.parent_candidate_id == candidate_id
        )
        deduped: list[str] = []
        for value in related:
            if value in candidate_by_id and value not in deduped:
                deduped.append(value)
        return deduped

    @staticmethod
    def _similarities_by_candidate_id(
        similarities: list[CandidateSimilarity],
    ) -> dict[frozenset[str], CandidateSimilarity]:
        return {
            frozenset((item.left_candidate_id, item.right_candidate_id)): item
            for item in similarities
        }

    @staticmethod
    def _sort_candidate_ids(
        candidate_ids: Iterable[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[str]:
        return [
            candidate.candidate_id
            for candidate in sorted(
                (
                    candidate_by_id[candidate_id]
                    for candidate_id in candidate_ids
                    if candidate_id in candidate_by_id
                ),
                key=lambda item: (
                    item.review_priority,
                    item.confidence,
                    item.occurrence_count,
                    item.surface,
                ),
                reverse=True,
            )
        ]

    @staticmethod
    def _warning_labels(
        candidate: ConceptCandidate,
        review_item: BootstrapReviewItem | None,
    ) -> list[str]:
        labels = [warning.warning_label for warning in candidate.warnings]
        if review_item is not None:
            labels.extend(warning.warning_label for warning in review_item.warnings)
        return AICandidateReviewInputBuilder._dedupe(labels)

    def _compress_evidence_texts(self, evidence: list[str]) -> list[str]:
        texts: list[str] = []
        for item in evidence[:3]:
            _, _, tail = item.partition(":")
            text = (tail or item).strip()
            if len(text) > self.max_evidence_text_length:
                text = text[: self.max_evidence_text_length - 1].rstrip() + "…"
            texts.append(text)
        return self._dedupe(texts)

    @staticmethod
    def _group_priority(
        group: CandidateSimilarityGroup,
        candidate_by_id: dict[str, ConceptCandidate],
        review_item_by_candidate_id: dict[str, BootstrapReviewItem],
    ) -> tuple[int, float, int]:
        review_priority = max(
            (
                review_item_by_candidate_id[candidate_id].review_priority
                if candidate_id in review_item_by_candidate_id
                else candidate_by_id[candidate_id].review_priority
            )
            for candidate_id in group.candidate_ids
            if candidate_id in candidate_by_id
        )
        return review_priority, group.score, len(group.candidate_ids)

    @staticmethod
    def _dedupe(values: Iterable[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))
