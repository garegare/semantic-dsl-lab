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

    EXCLUDED_WARNING_LABELS = {
        "heading_sentence_candidate",
        "section_title_candidate",
        "long_heading_candidate",
        "long_phrase_candidate",
    }
    STRONG_RELATION_WEIGHTS = {
        "same_surface": 6.0,
        "alias_candidate": 5.0,
        "parent_child_candidate": 4.5,
        "subspan_candidate": 4.0,
        "granularity_candidate": 3.5,
        "needs_ai_review": 2.0,
        "needs_human_review": 1.5,
        "related_context_candidate": 0.5,
    }
    TOPIC_AFFINITY_THRESHOLD = 3.0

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
        similarity_by_candidate_pair = self._similarity_by_candidate_pair(similarities)
        assigned: set[str] = set()
        inputs: list[AICandidateReviewInput] = []
        excluded_candidate_ids = {
            candidate.candidate_id
            for candidate in concept_candidates
            if self._is_excluded_candidate(
                candidate,
                review_item_by_candidate_id.get(candidate.candidate_id),
            )
        }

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
                review_item_by_candidate_id=review_item_by_candidate_id,
                similarity_by_candidate_pair=similarity_by_candidate_pair,
            )
            for batch_index, batch in enumerate(batches, start=1):
                batch_candidate_ids = batch["candidate_ids"]
                if not batch_candidate_ids:
                    continue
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
                        context_hints=batch["context_hints"],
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
            and candidate.candidate_id not in excluded_candidate_ids
        ]
        for batch in self._build_ungrouped_batches(
            ungrouped,
            assigned,
            candidate_by_id,
            review_item_by_candidate_id,
            similarity_by_candidate_pair,
        ):
            batch_candidate_ids = batch["candidate_ids"]
            if not batch_candidate_ids:
                continue
            inputs.append(
                self._build_input(
                    input_id=f"AIRI-{len(inputs) + 1:03d}",
                    group_id=None,
                    candidate_ids=batch_candidate_ids,
                    candidate_by_id=candidate_by_id,
                    review_item_by_candidate_id=review_item_by_candidate_id,
                    similarities_by_candidate_id=similarities_by_candidate_id,
                    context_hints=batch["context_hints"],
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
        review_item_by_candidate_id: dict[str, BootstrapReviewItem],
        similarity_by_candidate_pair: dict[frozenset[str], CandidateSimilarity],
    ) -> list[dict[str, list[str]]]:
        candidate_ids = [
            candidate.candidate_id
            for candidate in candidates
            if candidate.candidate_id not in assigned
        ]
        return self._partition_candidate_ids(
            candidate_ids=candidate_ids,
            candidate_by_id=candidate_by_id,
            review_item_by_candidate_id=review_item_by_candidate_id,
            similarity_by_candidate_pair=similarity_by_candidate_pair,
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
        context_hints: list[str],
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
            context_hints=context_hints[:5],
            source_summary=self._build_source_summary(
                candidates,
                candidate_by_id=candidate_by_id,
                context_hints=context_hints,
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
        context_hints: list[str],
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
        if context_hints:
            parts.append("context: " + " / ".join(context_hints[:3]))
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
        review_item_by_candidate_id: dict[str, BootstrapReviewItem],
        similarity_by_candidate_pair: dict[frozenset[str], CandidateSimilarity],
    ) -> list[dict[str, list[str]]]:
        if not candidate_ids:
            return []
        included_candidate_ids, excluded_candidate_ids = self._split_included_candidate_ids(
            candidate_ids,
            candidate_by_id,
            review_item_by_candidate_id,
        )
        if not included_candidate_ids:
            return []
        batches: list[dict[str, list[str]]] = []
        for type_key, typed_candidate_ids in self._group_candidate_ids_by_type(
            included_candidate_ids,
            candidate_by_id,
        ).items():
            del type_key
            components = self._topic_components(
                candidate_ids=typed_candidate_ids,
                candidate_by_id=candidate_by_id,
                similarity_by_candidate_pair=similarity_by_candidate_pair,
            )
            for component in components:
                batches.extend(
                    self._split_topic_component(
                        component=component,
                        candidate_by_id=candidate_by_id,
                        excluded_candidate_ids=excluded_candidate_ids,
                        similarity_by_candidate_pair=similarity_by_candidate_pair,
                    )
                )
        return batches

    def _split_topic_component(
        self,
        *,
        component: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
        excluded_candidate_ids: set[str],
        similarity_by_candidate_pair: dict[frozenset[str], CandidateSimilarity],
    ) -> list[dict[str, list[str]]]:
        sorted_component = self._sort_candidate_ids(component, candidate_by_id)
        if len(sorted_component) <= self.max_candidates_per_input:
            return [
                self._make_batch(
                    candidate_ids=sorted_component,
                    excluded_candidate_ids=excluded_candidate_ids,
                    candidate_by_id=candidate_by_id,
                )
            ]
        clusters: list[list[str]] = []
        for candidate_id in sorted_component:
            best_cluster: list[str] | None = None
            best_score = 0.0
            for cluster in clusters:
                if len(cluster) >= self.max_candidates_per_input:
                    continue
                score = self._cluster_affinity(
                    candidate_id=candidate_id,
                    cluster=cluster,
                    candidate_by_id=candidate_by_id,
                    similarity_by_candidate_pair=similarity_by_candidate_pair,
                )
                if score > best_score:
                    best_score = score
                    best_cluster = cluster
            if best_cluster is not None and best_score >= self.TOPIC_AFFINITY_THRESHOLD:
                best_cluster.append(candidate_id)
                continue
            clusters.append([candidate_id])
        batches: list[dict[str, list[str]]] = []
        for cluster in clusters:
            batches.append(
                self._make_batch(
                    candidate_ids=cluster,
                    excluded_candidate_ids=excluded_candidate_ids,
                    candidate_by_id=candidate_by_id,
                )
            )
        return batches

    def _topic_components(
        self,
        *,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
        similarity_by_candidate_pair: dict[frozenset[str], CandidateSimilarity],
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
                    for neighbor in self._topic_neighbors(
                        candidate_id=current,
                        candidates=remaining,
                        candidate_by_id=candidate_by_id,
                        similarity_by_candidate_pair=similarity_by_candidate_pair,
                    )
                    if neighbor in remaining
                )
            components.append(self._sort_candidate_ids(component, candidate_by_id))
        return sorted(components, key=len, reverse=True)

    def _topic_neighbors(
        self,
        *,
        candidate_id: str,
        candidates: set[str],
        candidate_by_id: dict[str, ConceptCandidate],
        similarity_by_candidate_pair: dict[frozenset[str], CandidateSimilarity],
    ) -> list[str]:
        return [
            other_id
            for other_id in candidates
            if other_id != candidate_id
            and self._candidate_affinity(
                candidate_by_id[candidate_id],
                candidate_by_id[other_id],
                similarity_by_candidate_pair.get(frozenset((candidate_id, other_id))),
            )
            >= self.TOPIC_AFFINITY_THRESHOLD
        ]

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
    def _similarity_by_candidate_pair(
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

    def _split_included_candidate_ids(
        self,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
        review_item_by_candidate_id: dict[str, BootstrapReviewItem],
    ) -> tuple[list[str], set[str]]:
        included: list[str] = []
        excluded: set[str] = set()
        for candidate_id in candidate_ids:
            candidate = candidate_by_id[candidate_id]
            review_item = review_item_by_candidate_id.get(candidate_id)
            if self._is_excluded_candidate(candidate, review_item):
                excluded.add(candidate_id)
                continue
            included.append(candidate_id)
        return included, excluded

    def _group_candidate_ids_by_type(
        self,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = {}
        for candidate_id in self._sort_candidate_ids(candidate_ids, candidate_by_id):
            candidate = candidate_by_id[candidate_id]
            type_key = self._effective_type(candidate, candidate_by_id)
            grouped.setdefault(type_key, []).append(candidate_id)
        return grouped

    def _effective_type(
        self,
        candidate: ConceptCandidate,
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> str:
        suggested_type = (candidate.suggested_type or "").strip()
        if suggested_type:
            return suggested_type
        if candidate.parent_candidate_id and candidate.parent_candidate_id in candidate_by_id:
            parent = candidate_by_id[candidate.parent_candidate_id]
            parent_type = (parent.suggested_type or "").strip()
            if parent_type:
                return parent_type
        return "unknown"

    def _candidate_affinity(
        self,
        left: ConceptCandidate,
        right: ConceptCandidate,
        similarity: CandidateSimilarity | None,
    ) -> float:
        score = 0.0
        if left.suggested_concept_id == right.suggested_concept_id:
            score += 3.0
        if left.parent_candidate_id and left.parent_candidate_id == right.parent_candidate_id:
            score += 3.0
        if (
            left.parent_candidate_id == right.candidate_id
            or right.parent_candidate_id == left.candidate_id
        ):
            score += 4.0
        if similarity is not None:
            score += self.STRONG_RELATION_WEIGHTS.get(similarity.relation_type, 0.0)
        if set(left.source_fragment_ids) & set(right.source_fragment_ids):
            score += 2.0
        if self._shared_heading_prefix(left.heading_paths, right.heading_paths):
            score += 2.0
        if self._surface_token_overlap(left.surface, right.surface):
            score += 1.5
        return score

    def _cluster_affinity(
        self,
        *,
        candidate_id: str,
        cluster: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
        similarity_by_candidate_pair: dict[frozenset[str], CandidateSimilarity],
    ) -> float:
        candidate = candidate_by_id[candidate_id]
        return max(
            self._candidate_affinity(
                candidate,
                candidate_by_id[member_id],
                similarity_by_candidate_pair.get(frozenset((candidate_id, member_id))),
            )
            for member_id in cluster
        )

    @staticmethod
    def _surface_token_overlap(left_surface: str, right_surface: str) -> bool:
        left_tokens = set(left_surface.lower().split())
        right_tokens = set(right_surface.lower().split())
        return bool(left_tokens & right_tokens)

    @staticmethod
    def _shared_heading_prefix(
        left_paths: list[list[str]],
        right_paths: list[list[str]],
    ) -> bool:
        for left in left_paths:
            for right in right_paths:
                if left and right and left[0] == right[0]:
                    return True
        return False

    def _make_batch(
        self,
        *,
        candidate_ids: list[str],
        excluded_candidate_ids: set[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> dict[str, list[str]]:
        return {
            "candidate_ids": self._sort_candidate_ids(candidate_ids, candidate_by_id),
            "context_hints": self._context_hints_for_batch(
                candidate_ids=candidate_ids,
                excluded_candidate_ids=excluded_candidate_ids,
                candidate_by_id=candidate_by_id,
            ),
        }

    def _context_hints_for_batch(
        self,
        *,
        candidate_ids: list[str],
        excluded_candidate_ids: set[str],
        candidate_by_id: dict[str, ConceptCandidate],
    ) -> list[str]:
        batch_candidates = [candidate_by_id[candidate_id] for candidate_id in candidate_ids]
        batch_fragment_ids = {
            fragment_id
            for candidate in batch_candidates
            for fragment_id in candidate.source_fragment_ids
        }
        batch_heading_roots = {
            path[0]
            for candidate in batch_candidates
            for path in candidate.heading_paths
            if path
        }
        hints: list[str] = []
        for candidate_id in excluded_candidate_ids:
            candidate = candidate_by_id[candidate_id]
            shares_fragment = bool(batch_fragment_ids & set(candidate.source_fragment_ids))
            shares_heading = any(
                path and path[0] in batch_heading_roots
                for path in candidate.heading_paths
            )
            if not shares_fragment and not shares_heading:
                continue
            hint = candidate.surface
            warning_labels = self._warning_labels(candidate, None)
            if warning_labels:
                hint += f" ({warning_labels[0]})"
            hints.append(hint)
        return self._dedupe(hints)[:5]

    def _is_excluded_candidate(
        self,
        candidate: ConceptCandidate,
        review_item: BootstrapReviewItem | None,
    ) -> bool:
        return any(
            label in self.EXCLUDED_WARNING_LABELS
            for label in self._warning_labels(candidate, review_item)
        )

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
