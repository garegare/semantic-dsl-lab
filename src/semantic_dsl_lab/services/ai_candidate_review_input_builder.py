import re
from collections import Counter
from collections.abc import Iterable
from itertools import combinations
from typing import Literal, TypedDict, cast

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateInputSimilarity,
    AICandidateManualReviewItem,
    AICandidateReviewBuildResult,
    AICandidateReviewInput,
    AICandidateReviewSkippedItem,
    BootstrapReviewItem,
    CandidateSimilarity,
    CandidateSimilarityGroup,
    ConceptCandidate,
)


class BatchSummary(TypedDict):
    group_id: str | None
    candidate_ids: list[str]
    candidates: list[AICandidateInputCandidate]
    similarities: list[AICandidateInputSimilarity]
    context_hints: list[str]
    source_summary: str | None
    reason_code: str
    reason_message: str
    suggested_types: list[str]
    relation_types: list[str]
    max_review_priority: int
    queue_type: Literal[
        "merge",
        "split",
        "context",
        "manual",
        "suppressed",
        "singleton",
    ] | None
    queue_reason: str | None
    queue_notes: list[str]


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
    LOW_PRIORITY_THRESHOLD = 1
    STRONG_RELATION_TYPES = {
        "same_surface",
        "alias_candidate",
        "parent_child_candidate",
        "subspan_candidate",
        "granularity_candidate",
        "needs_ai_review",
        "needs_human_review",
    }
    MERGE_RELATION_TYPES = {"same_surface", "alias_candidate", "needs_ai_review"}
    SPLIT_RELATION_TYPES = {
        "parent_child_candidate",
        "subspan_candidate",
        "granularity_candidate",
    }
    CONTEXT_RELATION_TYPES = {"related_context_candidate"}
    SPLIT_CANDIDATE_RELATIONS = {"part_of", "subspan_of", "granularity_of"}
    CONTEXT_ROLE_SET = {"context", "tool", "target", "role_context", "topic"}
    CONTEXT_WARNING_LABELS = {
        "weak_context_word",
        "related_context_candidate",
        "generic_surface_role",
        "verb_like_entity",
    }
    SPLIT_WARNING_LABELS = {
        "subspan_candidate",
        "granularity_candidate",
        "parent_child_candidate",
    }
    MANUAL_WARNING_LABELS = {
        "needs_human_review",
        "weak_candidate",
        "partial_candidate",
    }
    HUB_SURFACE_BLOCKLIST = {
        "API",
        "App",
        "GitHub",
        "Actions",
        "要求",
        "アクセス",
    }
    CONTEXT_SURFACE_BLOCKLIST = {
        "利用",
        "安全",
        "修復計画",
    }
    MERGE_MAX_WARNING_COUNT = 1
    LOW_CONFIDENCE_THRESHOLD = 0.45
    LOW_SIMILARITY_THRESHOLD = 0.6
    MAX_SPLIT_COMPONENT_SIZE = 4
    PROTECTED_REVIEW_PRIORITY_THRESHOLD = 3
    PROTECTED_CONFIDENCE_THRESHOLD = 0.2
    PROTECTED_VENDOR_PREFIXES = {
        "GitHub",
        "Azure",
        "AWS",
        "GCP",
        "Google",
        "HashiCorp",
        "Codespaces",
        "REST",
    }

    TASK = (
        "以下の候補を整理し、同じ概念としてまとめてよい候補、別概念として分けるべき候補、"
        "代表concept_id案、代表名、type、aliases、確認メモをJSONで返してください。"
        "候補を自動承認しないでください。"
    )

    @staticmethod
    def _normalize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @classmethod
    def _sanitize_surface(cls, text: str) -> str:
        return re.sub(r"\s+", " ", text.strip(" \t\r\n-:;,()[]{}"))

    @classmethod
    def _surface_key(cls, surface: str) -> str:
        return cls._normalize_surface(cls._sanitize_surface(surface))

    def __init__(
        self,
        *,
        max_candidates_per_input: int = 10,
        max_evidence_text_length: int = 120,
        contextual_merge_blocklist: list[str] | None = None,
        protected_phrases: list[str] | None = None,
        protected_singleton_terms: list[str] | None = None,
        contextual_protected_terms: list[str] | None = None,
        context_terms: list[str] | None = None,
        suppressed_terms: list[str] | None = None,
        manual_terms: list[str] | None = None,
    ) -> None:
        self.max_candidates_per_input = max(1, max_candidates_per_input)
        self.max_evidence_text_length = max(20, max_evidence_text_length)
        self.contextual_merge_blocklist = {
            surface.strip()
            for surface in (contextual_merge_blocklist or [])
            if surface.strip()
        }
        self.protected_phrases = {
            surface.strip()
            for surface in (protected_phrases or [])
            if surface.strip()
        }
        self.protected_singleton_terms = {
            surface.strip()
            for surface in (protected_singleton_terms or [])
            if surface.strip()
        }
        self.contextual_protected_terms = {
            surface.strip()
            for surface in (contextual_protected_terms or [])
            if surface.strip()
        }
        self.context_terms = {
            self._surface_key(surface)
            for surface in (context_terms or [])
            if self._surface_key(surface)
        }
        self.suppressed_terms = {
            self._surface_key(surface)
            for surface in (suppressed_terms or [])
            if self._surface_key(surface)
        }
        self.manual_terms = {
            self._surface_key(surface)
            for surface in (manual_terms or [])
            if self._surface_key(surface)
        }

    def build_inputs(
        self,
        *,
        concept_candidates: list[ConceptCandidate],
        review_items: list[BootstrapReviewItem],
        similarities: list[CandidateSimilarity],
        similarity_groups: list[CandidateSimilarityGroup],
        max_inputs: int | None = None,
    ) -> list[AICandidateReviewInput]:
        return self.build_review_artifacts(
            concept_candidates=concept_candidates,
            review_items=review_items,
            similarities=similarities,
            similarity_groups=similarity_groups,
            max_inputs=max_inputs,
        ).ai_review_inputs

    def build_review_artifacts(
        self,
        *,
        concept_candidates: list[ConceptCandidate],
        review_items: list[BootstrapReviewItem],
        similarities: list[CandidateSimilarity],
        similarity_groups: list[CandidateSimilarityGroup],
        max_inputs: int | None = None,
    ) -> AICandidateReviewBuildResult:
        candidate_by_id = {candidate.candidate_id: candidate for candidate in concept_candidates}
        review_item_by_candidate_id = {
            item.candidate_id: item for item in review_items if item.candidate_type == "concept"
        }
        similarities_by_candidate_id = self._similarities_by_candidate_id(similarities)
        similarity_by_candidate_pair = self._similarity_by_candidate_pair(similarities)
        assigned: set[str] = set()
        inputs: list[AICandidateReviewInput] = []
        merge_inputs: list[AICandidateReviewInput] = []
        split_inputs: list[AICandidateReviewInput] = []
        context_items: list[AICandidateManualReviewItem] = []
        singleton_items: list[AICandidateManualReviewItem] = []
        suppressed_items: list[AICandidateManualReviewItem] = []
        manual_items: list[AICandidateManualReviewItem] = []
        skipped_items: list[AICandidateReviewSkippedItem] = []
        queue_reason_counts: dict[str, Counter[str]] = {
            "merge": Counter(),
            "split": Counter(),
            "context": Counter(),
            "singleton": Counter(),
            "suppressed": Counter(),
            "manual": Counter(),
        }
        excluded_candidate_ids = {
            candidate.candidate_id
            for candidate in concept_candidates
            if self._is_excluded_candidate(
                candidate,
                review_item_by_candidate_id.get(candidate.candidate_id),
            )
        }
        llm_input_limit_reached = False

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
                group_id = (
                    group.group_id if len(batches) == 1 else f"{group.group_id}-{batch_index}"
                )
                batch_summary = self._batch_summary(
                    group_id=group_id,
                    candidate_ids=batch_candidate_ids,
                    candidate_by_id=candidate_by_id,
                    review_item_by_candidate_id=review_item_by_candidate_id,
                    similarities_by_candidate_id=similarities_by_candidate_id,
                    context_hints=batch["context_hints"],
                )
                for decomposed_summary in self._decompose_batch_summary(batch_summary):
                    (
                        queue_inputs,
                        queue_context_items,
                        queue_singleton_items,
                        queue_suppressed_items,
                        queue_manual_items,
                        queue_skipped_items,
                        inputs,
                        merge_inputs,
                        split_inputs,
                        llm_input_limit_reached,
                    ) = self._append_queue_outputs(
                        batch_summary=decomposed_summary,
                        all_inputs=inputs,
                        merge_inputs=merge_inputs,
                        split_inputs=split_inputs,
                        context_items=context_items,
                        singleton_items=singleton_items,
                        suppressed_items=suppressed_items,
                        manual_items=manual_items,
                        skipped_items=skipped_items,
                        max_inputs=max_inputs,
                        llm_input_limit_reached=llm_input_limit_reached,
                    )
                    del queue_inputs, queue_context_items, queue_manual_items, queue_skipped_items
                    for queue_name, reason in self._queue_reason_entries(decomposed_summary):
                        queue_reason_counts[queue_name][reason] += 1
                skipped_items.extend(
                    self._build_excluded_candidate_skipped_items(
                        group_id=group_id,
                        candidate_ids=batch.get("excluded_candidate_ids", []),
                        candidate_by_id=candidate_by_id,
                        review_item_by_candidate_id=review_item_by_candidate_id,
                    )
                )
                assigned.update(batch_candidate_ids)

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
            batch_summary = self._batch_summary(
                group_id=None,
                candidate_ids=batch_candidate_ids,
                candidate_by_id=candidate_by_id,
                review_item_by_candidate_id=review_item_by_candidate_id,
                similarities_by_candidate_id=similarities_by_candidate_id,
                context_hints=batch["context_hints"],
            )
            for decomposed_summary in self._decompose_batch_summary(batch_summary):
                (
                    queue_inputs,
                    queue_context_items,
                    queue_singleton_items,
                    queue_suppressed_items,
                    queue_manual_items,
                    queue_skipped_items,
                    inputs,
                    merge_inputs,
                    split_inputs,
                    llm_input_limit_reached,
                ) = self._append_queue_outputs(
                    batch_summary=decomposed_summary,
                    all_inputs=inputs,
                    merge_inputs=merge_inputs,
                    split_inputs=split_inputs,
                    context_items=context_items,
                    singleton_items=singleton_items,
                    suppressed_items=suppressed_items,
                    manual_items=manual_items,
                    skipped_items=skipped_items,
                    max_inputs=max_inputs,
                    llm_input_limit_reached=llm_input_limit_reached,
                )
                del (
                    queue_inputs,
                    queue_context_items,
                    queue_singleton_items,
                    queue_suppressed_items,
                    queue_manual_items,
                    queue_skipped_items,
                )
                for queue_name, reason in self._queue_reason_entries(decomposed_summary):
                    queue_reason_counts[queue_name][reason] += 1
            skipped_items.extend(
                self._build_excluded_candidate_skipped_items(
                    group_id=None,
                    candidate_ids=batch.get("excluded_candidate_ids", []),
                    candidate_by_id=candidate_by_id,
                    review_item_by_candidate_id=review_item_by_candidate_id,
                )
            )
            assigned.update(batch_candidate_ids)
        remaining_excluded_candidate_ids = sorted(excluded_candidate_ids - assigned)
        skipped_items.extend(
            self._build_excluded_candidate_skipped_items(
                group_id=None,
                candidate_ids=remaining_excluded_candidate_ids,
                candidate_by_id=candidate_by_id,
                review_item_by_candidate_id=review_item_by_candidate_id,
            )
        )
        if llm_input_limit_reached:
            skipped_items.append(
                AICandidateReviewSkippedItem(
                    skipped_item_id=f"AISK-{len(skipped_items) + 1:03d}",
                    group_id=None,
                    candidate_ids=[],
                    candidate_surfaces=[],
                    reason_code="max_inputs_reached_summary",
                    reason_message="一部の LLM 対象候補を input 上限のため manual に回した。",
                )
            )
        return AICandidateReviewBuildResult(
            ai_review_inputs=inputs,
            ai_merge_review_inputs=merge_inputs,
            ai_split_review_inputs=split_inputs,
            ai_context_review_items=context_items,
            ai_singleton_candidate_items=singleton_items,
            ai_suppressed_items=suppressed_items,
            ai_manual_review_items=manual_items,
            ai_review_input_skipped=skipped_items,
            ai_review_queue_summary=self._build_queue_summary(
                merge_inputs=merge_inputs,
                split_inputs=split_inputs,
                context_items=context_items,
                singleton_items=singleton_items,
                suppressed_items=suppressed_items,
                manual_items=manual_items,
                queue_reason_counts=queue_reason_counts,
            ),
        )

    def _decompose_batch_summary(
        self,
        batch_summary: BatchSummary,
    ) -> list[BatchSummary]:
        candidates = batch_summary["candidates"]
        similarities = batch_summary["similarities"]
        if len(candidates) <= 1:
            return [batch_summary]
        candidate_by_id = {candidate.candidate_id: candidate for candidate in candidates}
        context_candidate_ids = {
            candidate.candidate_id
            for candidate in candidates
            if self._is_context_only_candidate(candidate, similarities)
        }
        leaf_candidate_ids = {
            candidate.candidate_id
            for candidate in candidates
            if self._is_leaf_candidate(candidate, similarities)
        }
        hub_candidate_ids = {
            candidate.candidate_id
            for candidate in candidates
            if self._is_hub_candidate(candidate, similarities)
        }
        detached_context_ids = sorted(context_candidate_ids)
        detached_manual_ids = sorted(
            (
                leaf_candidate_ids | hub_candidate_ids
            )
            - context_candidate_ids
        )
        core_candidate_ids = [
            candidate.candidate_id
            for candidate in candidates
            if candidate.candidate_id
            not in (context_candidate_ids | leaf_candidate_ids | hub_candidate_ids)
        ]
        core_summaries = self._core_component_summaries(
            batch_summary=batch_summary,
            core_candidate_ids=core_candidate_ids,
            candidate_by_id=candidate_by_id,
            similarities=similarities,
        )
        if not core_summaries and not detached_context_ids and detached_manual_ids:
            return [batch_summary]
        detached_summaries: list[BatchSummary] = []
        if detached_context_ids:
            detached_summaries.append(
                self._filtered_batch_summary(
                    batch_summary,
                    candidate_ids=detached_context_ids,
                    forced_queue_type="context",
                    forced_queue_reason=None,
                    forced_queue_notes=[
                        "hub/generic/context 候補を分離し、LLM 対象から除外した。"
                    ],
                )
            )
        if detached_manual_ids:
            detached_summaries.append(
                self._filtered_batch_summary(
                    batch_summary,
                    candidate_ids=detached_manual_ids,
                    forced_queue_type=None,
                    forced_queue_reason=None,
                    forced_queue_notes=[
                        "hub/generic/leaf 候補を component 接続から外し、"
                        "singleton/manual 再分類した。"
                    ],
                )
            )
        if not core_summaries and not detached_summaries:
            return [batch_summary]
        return [*core_summaries, *detached_summaries] or [batch_summary]

    def _core_component_summaries(
        self,
        *,
        batch_summary: BatchSummary,
        core_candidate_ids: list[str],
        candidate_by_id: dict[str, AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
    ) -> list[BatchSummary]:
        if not core_candidate_ids:
            return []
        components = self._strong_relation_components(
            candidate_ids=core_candidate_ids,
            candidate_by_id=candidate_by_id,
            similarities=similarities,
        )
        if not components:
            components = [[candidate_id] for candidate_id in core_candidate_ids]
        if len(core_candidate_ids) > 1 and all(len(component) == 1 for component in components):
            components = [self._sort_input_candidate_ids(core_candidate_ids, candidate_by_id)]
        summaries: list[BatchSummary] = []
        for component in components:
            for subcomponent in self._subdivide_component(
                component=component,
                candidate_by_id=candidate_by_id,
                similarities=similarities,
            ):
                summaries.append(
                    self._filtered_batch_summary(
                        batch_summary,
                        candidate_ids=subcomponent,
                        forced_queue_type=None,
                        forced_queue_reason=None,
                        forced_queue_notes=None,
                    )
                )
        return summaries

    def _filtered_batch_summary(
        self,
        batch_summary: BatchSummary,
        *,
        candidate_ids: list[str],
        forced_queue_type: Literal["merge", "split", "context", "manual"] | None,
        forced_queue_reason: str | None,
        forced_queue_notes: list[str] | None,
    ) -> BatchSummary:
        candidate_id_set = set(candidate_ids)
        candidates = [
            candidate
            for candidate in batch_summary["candidates"]
            if candidate.candidate_id in candidate_id_set
        ]
        similarities = [
            similarity
            for similarity in batch_summary["similarities"]
            if similarity.left_candidate_id in candidate_id_set
            and similarity.right_candidate_id in candidate_id_set
        ]
        max_review_priority = max(
            (candidate.review_priority or 0) for candidate in candidates
        ) if candidates else 0
        queue_type: Literal[
            "merge",
            "split",
            "context",
            "manual",
            "suppressed",
            "singleton",
        ]
        queue_reason: str
        queue_notes: list[str]
        if len(candidates) == 1:
            (
                queue_type,
                queue_reason,
                queue_notes,
                _reason_code,
                _reason_message,
            ) = self._classify_singleton(
                candidate=candidates[0],
                similarities=similarities,
                max_review_priority=max_review_priority,
            )
        else:
            queue_type, queue_reason, queue_notes = self._classify_queue(
                candidates=candidates,
                similarities=similarities,
                max_review_priority=max_review_priority,
            )
        if forced_queue_type is not None:
            queue_type = forced_queue_type
            if forced_queue_type == "context":
                queue_reason = self._context_reason(
                    candidates,
                    {item.relation_type for item in similarities},
                    {warning for candidate in candidates for warning in candidate.warnings},
                )
            elif forced_queue_type == "manual":
                queue_reason = forced_queue_reason or "detached_ambiguous_candidate"
        if forced_queue_reason is not None and forced_queue_type != "manual":
            queue_reason = forced_queue_reason
        if forced_queue_notes:
            queue_notes = self._dedupe([*queue_notes, *forced_queue_notes])
        context_hints = list(batch_summary["context_hints"])
        if forced_queue_type != "context":
            context_hints.extend(
                candidate.surface
                for candidate in batch_summary["candidates"]
                if candidate.candidate_id not in candidate_id_set
                and self._is_context_candidate(candidate)
            )
        source_summary = batch_summary["source_summary"]
        return {
            "group_id": batch_summary["group_id"],
            "candidate_ids": [candidate.candidate_id for candidate in candidates],
            "candidates": candidates,
            "similarities": similarities,
            "context_hints": self._dedupe(context_hints)[:5],
            "source_summary": source_summary,
            "reason_code": batch_summary["reason_code"],
            "reason_message": batch_summary["reason_message"],
            "suggested_types": self._dedupe(
                (candidate.suggested_type or "").strip() for candidate in candidates
            ),
            "relation_types": self._dedupe(item.relation_type for item in similarities),
            "max_review_priority": max_review_priority,
            "queue_type": queue_type,
            "queue_reason": queue_reason,
            "queue_notes": queue_notes,
        }

    def _append_queue_outputs(
        self,
        *,
        batch_summary: BatchSummary,
        all_inputs: list[AICandidateReviewInput],
        merge_inputs: list[AICandidateReviewInput],
        split_inputs: list[AICandidateReviewInput],
        context_items: list[AICandidateManualReviewItem],
        singleton_items: list[AICandidateManualReviewItem],
        suppressed_items: list[AICandidateManualReviewItem],
        manual_items: list[AICandidateManualReviewItem],
        skipped_items: list[AICandidateReviewSkippedItem],
        max_inputs: int | None,
        llm_input_limit_reached: bool,
    ) -> tuple[
        list[AICandidateReviewInput],
        list[AICandidateManualReviewItem],
        list[AICandidateManualReviewItem],
        list[AICandidateManualReviewItem],
        list[AICandidateManualReviewItem],
        list[AICandidateReviewSkippedItem],
        list[AICandidateReviewInput],
        list[AICandidateReviewInput],
        list[AICandidateReviewInput],
        bool,
    ]:
        queue_type = batch_summary["queue_type"]
        if queue_type in {"merge", "split"}:
            llm_queue_type = cast(Literal["merge", "split"], queue_type)
            inputs_allowed = max_inputs is None or len(all_inputs) < max_inputs
            if inputs_allowed and self._should_send_to_llm(batch_summary):
                review_input = self._build_input(
                    input_id=f"AIRI-{len(all_inputs) + 1:03d}",
                    group_id=batch_summary["group_id"],
                    batch_summary=batch_summary,
                    queue_type=llm_queue_type,
                )
                all_inputs.append(review_input)
                if llm_queue_type == "merge":
                    merge_inputs.append(review_input)
                else:
                    split_inputs.append(review_input)
            else:
                if not inputs_allowed:
                    llm_input_limit_reached = True
                    batch_summary["queue_type"] = "manual"
                    batch_summary["queue_reason"] = "max_inputs_reached"
                    batch_summary["queue_notes"] = [
                        "LLM input 上限に達したため manual queue へ回した。"
                    ]
                    batch_summary["reason_code"] = "max_inputs_reached"
                    batch_summary["reason_message"] = (
                        "LLM input 上限に達したため人間確認へ回す。"
                    )
                manual_items.append(self._build_manual_review_item(batch_summary))
                skipped_items.append(self._build_skipped_item(batch_summary))
        elif queue_type == "context":
            context_items.append(self._build_manual_review_item(batch_summary))
            skipped_items.append(self._build_skipped_item(batch_summary))
        elif queue_type == "singleton":
            singleton_items.append(self._build_manual_review_item(batch_summary))
            skipped_items.append(self._build_skipped_item(batch_summary))
        elif queue_type == "suppressed":
            suppressed_items.append(self._build_manual_review_item(batch_summary))
            skipped_items.append(self._build_skipped_item(batch_summary))
        else:
            manual_items.append(self._build_manual_review_item(batch_summary))
            skipped_items.append(self._build_skipped_item(batch_summary))
        return (
            all_inputs,
            context_items,
            singleton_items,
            suppressed_items,
            manual_items,
            skipped_items,
            all_inputs,
            merge_inputs,
            split_inputs,
            llm_input_limit_reached,
        )

    @staticmethod
    def _queue_reason_entries(
        batch_summary: BatchSummary,
    ) -> list[tuple[str, str]]:
        queue_type = batch_summary.get("queue_type")
        queue_reason = batch_summary.get("queue_reason")
        if queue_type is None or queue_reason is None:
            return []
        return [(queue_type, queue_reason)]

    def _build_queue_summary(
        self,
        *,
        merge_inputs: list[AICandidateReviewInput],
        split_inputs: list[AICandidateReviewInput],
        context_items: list[AICandidateManualReviewItem],
        singleton_items: list[AICandidateManualReviewItem],
        suppressed_items: list[AICandidateManualReviewItem],
        manual_items: list[AICandidateManualReviewItem],
        queue_reason_counts: dict[str, Counter[str]],
    ) -> dict[str, object]:
        return {
            "merge_inputs": len(merge_inputs),
            "split_inputs": len(split_inputs),
            "context_items": len(context_items),
            "singleton_candidate_items": len(singleton_items),
            "suppressed_items": len(suppressed_items),
            "manual_items": len(manual_items),
            "merge_candidates": sum(len(item.candidates) for item in merge_inputs),
            "split_candidates": sum(len(item.candidates) for item in split_inputs),
            "context_candidates": sum(len(item.candidates) for item in context_items),
            "singleton_candidates": sum(len(item.candidates) for item in singleton_items),
            "suppressed_candidates": sum(len(item.candidates) for item in suppressed_items),
            "manual_candidates": sum(len(item.candidates) for item in manual_items),
            "queue_reason_counts": {
                queue_name: dict(sorted(counter.items()))
                for queue_name, counter in queue_reason_counts.items()
                if counter
            },
        }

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
        batch_summary: BatchSummary,
        queue_type: Literal["merge", "split"],
    ) -> AICandidateReviewInput:
        return AICandidateReviewInput(
            input_id=input_id,
            group_id=group_id,
            task=self.TASK,
            candidates=[
                candidate.model_copy(
                    update={
                        "queue_type": queue_type,
                        "queue_reason": batch_summary["queue_reason"],
                        "queue_notes": list(batch_summary["queue_notes"]),
                    }
                )
                for candidate in batch_summary["candidates"]
            ],
            similarities=batch_summary["similarities"],
            context_hints=batch_summary["context_hints"][:5],
            queue_type=queue_type,
            queue_reason=batch_summary["queue_reason"],
            queue_notes=list(batch_summary["queue_notes"]),
            source_summary=batch_summary["source_summary"],
        )

    def _to_input_candidate(
        self,
        candidate: ConceptCandidate,
        review_item: BootstrapReviewItem | None,
    ) -> AICandidateInputCandidate:
        return AICandidateInputCandidate(
            candidate_id=candidate.candidate_id,
            surface=candidate.surface,
            local_concept_id=candidate.local_concept_id,
            suggested_concept_id=candidate.suggested_concept_id,
            suggested_type=candidate.suggested_type,
            aliases=candidate.aliases[:10],
            roles=list(candidate.roles),
            confidence=candidate.confidence,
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
            queue_type=None,
            queue_reason=None,
            queue_notes=[],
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
        local_excluded_candidate_ids = self._relevant_excluded_candidate_ids(
            candidate_ids=candidate_ids,
            excluded_candidate_ids=excluded_candidate_ids,
            candidate_by_id=candidate_by_id,
        )
        return {
            "candidate_ids": self._sort_candidate_ids(candidate_ids, candidate_by_id),
            "context_hints": self._context_hints_for_batch(
                candidate_ids=candidate_ids,
                excluded_candidate_ids=local_excluded_candidate_ids,
                candidate_by_id=candidate_by_id,
            ),
            "excluded_candidate_ids": local_excluded_candidate_ids,
        }

    def _context_hints_for_batch(
        self,
        *,
        candidate_ids: list[str],
        excluded_candidate_ids: Iterable[str],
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

    def _relevant_excluded_candidate_ids(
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
        return [
            candidate_id
            for candidate_id in excluded_candidate_ids
            if candidate_id in candidate_by_id
            and (
                bool(batch_fragment_ids & set(candidate_by_id[candidate_id].source_fragment_ids))
                or any(
                    path and path[0] in batch_heading_roots
                    for path in candidate_by_id[candidate_id].heading_paths
                )
            )
        ]

    def _is_excluded_candidate(
        self,
        candidate: ConceptCandidate,
        review_item: BootstrapReviewItem | None,
    ) -> bool:
        return any(
            label in self.EXCLUDED_WARNING_LABELS
            for label in self._warning_labels(candidate, review_item)
        )

    def _batch_summary(
        self,
        *,
        group_id: str | None,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
        review_item_by_candidate_id: dict[str, BootstrapReviewItem],
        similarities_by_candidate_id: dict[frozenset[str], CandidateSimilarity],
        context_hints: list[str],
    ) -> BatchSummary:
        candidates = [candidate_by_id[candidate_id] for candidate_id in candidate_ids]
        input_candidates = [
            self._to_input_candidate(
                candidate,
                review_item_by_candidate_id.get(candidate.candidate_id),
            )
            for candidate in candidates
        ]
        input_similarities = self._collect_input_similarities(
            candidate_ids=candidate_ids,
            similarities_by_candidate_id=similarities_by_candidate_id,
        )
        relation_types = self._dedupe(item.relation_type for item in input_similarities)
        suggested_types = self._dedupe(
            (candidate.suggested_type or "").strip() for candidate in candidates
        )
        max_review_priority = max(
            (
                review_item_by_candidate_id[candidate.candidate_id].review_priority
                if candidate.candidate_id in review_item_by_candidate_id
                else candidate.review_priority
            )
            for candidate in candidates
        )
        queue_type: Literal[
            "merge",
            "split",
            "context",
            "manual",
            "suppressed",
            "singleton",
        ]
        queue_reason: str
        queue_notes: list[str]
        if len(input_candidates) == 1:
            (
                queue_type,
                queue_reason,
                queue_notes,
                reason_code,
                reason_message,
            ) = self._classify_singleton(
                candidate=input_candidates[0],
                similarities=input_similarities,
                max_review_priority=max_review_priority,
            )
        else:
            reason_code, reason_message = self._manual_reason(
                candidates=input_candidates,
                similarities=input_similarities,
                max_review_priority=max_review_priority,
            )
            queue_type, queue_reason, queue_notes = self._classify_queue(
                candidates=input_candidates,
                similarities=input_similarities,
                max_review_priority=max_review_priority,
            )
        return {
            "group_id": group_id,
            "candidate_ids": candidate_ids,
            "candidates": input_candidates,
            "similarities": input_similarities,
            "context_hints": context_hints[:5],
            "source_summary": self._build_source_summary(
                candidates,
                candidate_by_id=candidate_by_id,
                context_hints=context_hints,
            ),
            "reason_code": reason_code,
            "reason_message": reason_message,
            "suggested_types": suggested_types,
            "relation_types": relation_types,
            "max_review_priority": max_review_priority,
            "queue_type": queue_type,
            "queue_reason": queue_reason,
            "queue_notes": queue_notes,
        }

    def _should_send_to_llm(self, batch_summary: BatchSummary) -> bool:
        candidates = batch_summary["candidates"]
        similarities = batch_summary["similarities"]
        return (
            batch_summary["queue_type"] in {"merge", "split"}
            and isinstance(candidates, list)
            and len(candidates) > 1
            and isinstance(similarities, list)
            and (
                any(
                    isinstance(item, AICandidateInputSimilarity)
                    and item.relation_type in self.STRONG_RELATION_TYPES
                    for item in similarities
                )
                or batch_summary["queue_type"] == "merge"
                and self._same_suggested_concept_id(candidates)
            )
        )

    def _classify_queue(
        self,
        *,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
        max_review_priority: int,
    ) -> tuple[
        Literal["merge", "split", "context", "manual"],
        str,
        list[str],
    ]:
        relation_types = {item.relation_type for item in similarities}
        warnings = {warning for candidate in candidates for warning in candidate.warnings}
        if any(self._is_manual_candidate(candidate) for candidate in candidates):
            return (
                "manual",
                "manual_profile_term",
                ["profile で manual_terms に指定された候補を含むため manual queue へ回す。"],
            )
        protected_candidates = [
            candidate for candidate in candidates if self._is_protected_candidate(candidate)
        ]
        if self._is_context_batch(candidates, similarities):
            return (
                "context",
                self._context_reason(candidates, relation_types, warnings),
                ["context 候補のため LLM merge/split queue に入れない。"],
            )
        if self._is_split_batch(candidates, similarities, relation_types, warnings):
            return (
                "split",
                self._split_reason(candidates, relation_types, warnings),
                ["subspan/granularity/parent-child 系候補のため split queue で扱う。"],
            )
        if self._is_merge_batch(candidates, similarities, warnings):
            return (
                "merge",
                self._merge_reason(candidates, relation_types),
                ["同義・表記ゆれ整理向けのため merge queue で扱う。"],
            )
        if (
            any(self._is_low_confidence_candidate(candidate) for candidate in candidates)
            and not protected_candidates
        ):
            return (
                "manual",
                "low_confidence",
                ["confidence が低く分類が不安定なため manual queue へ回す。"],
            )
        if max_review_priority < self.LOW_PRIORITY_THRESHOLD:
            return (
                "manual",
                "low_priority",
                ["優先度が低く LLM 整理益が小さいため manual queue へ回す。"],
            )
        if not similarities:
            protected_queue = self._protected_fallback_queue(
                candidates=candidates,
                relation_types=relation_types,
            )
            if protected_queue is not None:
                return protected_queue
            return (
                "manual",
                "no_similarity",
                ["類似関係が弱く queue 判定ができないため manual queue へ回す。"],
            )
        protected_queue = self._protected_fallback_queue(
            candidates=candidates,
            relation_types=relation_types,
        )
        if protected_queue is not None:
            return protected_queue
        return (
            "manual",
            "ambiguous_group",
            ["merge/split/context のいずれにも寄せ切れないため manual queue へ回す。"],
        )

    def _classify_singleton(
        self,
        *,
        candidate: AICandidateInputCandidate,
        similarities: list[AICandidateInputSimilarity],
        max_review_priority: int,
    ) -> tuple[
        Literal["context", "manual", "suppressed", "singleton"],
        str,
        list[str],
        str,
        str,
    ]:
        del similarities, max_review_priority
        if self._is_context_singleton_candidate(candidate):
            return (
                "context",
                "context_singleton",
                ["文脈語の単独候補のため context items へ送る。"],
                "context_singleton",
                "概念そのものではなく利用文脈候補のため context items へ回す。",
            )
        if self._is_manual_candidate(candidate):
            return (
                "manual",
                "manual_profile_term",
                ["profile で manual_terms に指定された単独候補のため manual に残す。"],
                "manual_profile_term",
                "profile で manual_terms に指定されたため人間確認へ回す。",
            )
        if self._is_suppressible_singleton_candidate(candidate):
            return (
                "suppressed",
                "suppressible_singleton",
                ["弱い単独候補のため suppressed items へ送る。"],
                "suppressible_singleton",
                "文の切れ端や弱い一般語のため suppressed items へ回す。",
            )
        if self._is_protected_candidate(candidate):
            if self._requires_manual_singleton_review(candidate):
                return (
                    "manual",
                    "protected_singleton_ambiguous",
                    ["保護対象だが type や resource 化判断が曖昧なため manual に残す。"],
                    "protected_singleton_ambiguous",
                    "重要語だが type や resource 化価値の判断が曖昧なため人間確認へ回す。",
                )
            return (
                "singleton",
                "protected_singleton",
                ["重要な技術語の単独候補として保持する。"],
                "protected_singleton",
                "重要語・製品名・技術語の単独候補として保持する。",
            )
        return (
            "suppressed",
            "suppressible_singleton",
            ["保護条件を満たさない弱い単独候補のため suppressed items へ送る。"],
            "suppressible_singleton",
            "保護条件を満たさない弱い単独候補のため suppressed items へ回す。",
        )

    def _is_merge_batch(
        self,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
        warnings: set[str],
    ) -> bool:
        if len(candidates) <= 1:
            return False
        if warnings & (self.SPLIT_WARNING_LABELS | self.CONTEXT_WARNING_LABELS):
            return False
        if any(self._is_context_candidate(candidate) for candidate in candidates):
            return False
        if any(self._is_low_confidence_candidate(candidate) for candidate in candidates):
            return False
        if any(len(candidate.warnings) > self.MERGE_MAX_WARNING_COUNT for candidate in candidates):
            return False
        if any(
            item.relation_type in self.SPLIT_RELATION_TYPES | self.CONTEXT_RELATION_TYPES
            for item in similarities
        ):
            return False
        if any(set(candidate.warnings) & self.MANUAL_WARNING_LABELS for candidate in candidates):
            return False
        return any(
            item.relation_type in self.MERGE_RELATION_TYPES for item in similarities
        ) or self._same_suggested_concept_id(candidates)

    def _is_split_batch(
        self,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
        relation_types: set[str],
        warnings: set[str],
    ) -> bool:
        if warnings & self.SPLIT_WARNING_LABELS:
            return True
        if relation_types & self.SPLIT_RELATION_TYPES:
            return True
        return any(
            candidate.candidate_relation in self.SPLIT_CANDIDATE_RELATIONS
            or bool(candidate.parent_candidate_id)
            for candidate in candidates
        )

    def _is_context_batch(
        self,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
    ) -> bool:
        if not candidates:
            return False
        if any(self._is_protected_candidate(candidate) for candidate in candidates):
            return False
        if (
            any(item.relation_type in self.CONTEXT_RELATION_TYPES for item in similarities)
            and all(
                self._is_context_only_candidate(candidate, similarities)
                for candidate in candidates
            )
        ):
            return True
        return all(self._is_context_candidate(candidate) for candidate in candidates)

    def _detachable_context_candidate_ids(
        self,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
    ) -> list[str]:
        ids = [
            candidate.candidate_id
            for candidate in candidates
            if self._is_context_only_candidate(candidate, similarities)
        ]
        return ids if 0 < len(ids) < len(candidates) else []

    def _detachable_manual_candidate_ids(
        self,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
    ) -> list[str]:
        candidate_ids = {candidate.candidate_id for candidate in candidates}
        ids = [
            candidate.candidate_id
            for candidate in candidates
            if self._should_detach_to_manual(candidate, similarities, candidate_ids)
        ]
        return ids if 0 < len(ids) < len(candidates) else []

    def _is_context_only_candidate(
        self,
        candidate: AICandidateInputCandidate,
        similarities: list[AICandidateInputSimilarity],
    ) -> bool:
        if self._is_protected_candidate(candidate):
            return False
        if self._is_context_blocklisted_surface(candidate.surface):
            return True
        relations = self._candidate_relation_types(candidate.candidate_id, similarities)
        if relations & self.SPLIT_RELATION_TYPES:
            return False
        if candidate.candidate_relation in self.SPLIT_CANDIDATE_RELATIONS:
            return False
        if set(candidate.warnings) & self.SPLIT_WARNING_LABELS:
            return False
        return self._is_context_candidate(candidate)

    def _should_detach_to_manual(
        self,
        candidate: AICandidateInputCandidate,
        similarities: list[AICandidateInputSimilarity],
        candidate_ids: set[str],
    ) -> bool:
        del candidate_ids
        if self._is_protected_candidate(candidate):
            return False
        surface = candidate.surface.strip()
        relations = self._candidate_relation_types(candidate.candidate_id, similarities)
        return (
            "reference_derived_candidate" in candidate.warnings
            and len(surface) <= 3
            and " " not in surface
            and relations <= self.SPLIT_RELATION_TYPES
        )

    def _is_leaf_candidate(
        self,
        candidate: AICandidateInputCandidate,
        similarities: list[AICandidateInputSimilarity],
    ) -> bool:
        if self._is_protected_candidate(candidate):
            return False
        warning_set = set(candidate.warnings)
        relations = self._candidate_relation_types(candidate.candidate_id, similarities)
        return bool(
            warning_set & {"weak_context_word", "generic_surface_role"}
            or (
                (
                    ("subspan_candidate" in warning_set or "subspan_candidate" in relations)
                    and "reference_derived_candidate" in warning_set
                )
                and self._is_short_surface(candidate.surface)
            )
        )

    def _is_hub_candidate(
        self,
        candidate: AICandidateInputCandidate,
        similarities: list[AICandidateInputSimilarity],
    ) -> bool:
        if self._is_protected_candidate(candidate):
            return False
        surface = candidate.surface.strip()
        warning_set = set(candidate.warnings)
        role_set = set(candidate.roles)
        relations = self._candidate_relation_types(candidate.candidate_id, similarities)
        if self._is_hub_blocklisted_surface(surface):
            return True
        if role_set and role_set <= self.CONTEXT_ROLE_SET and self._is_short_surface(surface):
            return True
        if (
            "reference_derived_candidate" in warning_set
            and self._is_short_surface(surface)
            and relations & self.SPLIT_RELATION_TYPES
        ):
            return True
        return False

    def _strong_relation_components(
        self,
        *,
        candidate_ids: list[str],
        candidate_by_id: dict[str, AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
    ) -> list[list[str]]:
        remaining = set(candidate_ids)
        adjacency: dict[str, set[str]] = {
            candidate_id: set() for candidate_id in candidate_ids
        }
        for candidate_id in candidate_ids:
            candidate = candidate_by_id[candidate_id]
            parent_candidate_id = candidate.parent_candidate_id
            if parent_candidate_id and parent_candidate_id in adjacency:
                adjacency[candidate_id].add(parent_candidate_id)
                adjacency[parent_candidate_id].add(candidate_id)
        for similarity in similarities:
            if (
                similarity.left_candidate_id not in remaining
                or similarity.right_candidate_id not in remaining
            ):
                continue
            if self._is_strong_component_edge(similarity, candidate_by_id):
                adjacency[similarity.left_candidate_id].add(similarity.right_candidate_id)
                adjacency[similarity.right_candidate_id].add(similarity.left_candidate_id)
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
                stack.extend(neighbor for neighbor in adjacency[current] if neighbor in remaining)
            components.append(self._sort_input_candidate_ids(component, candidate_by_id))
        return sorted(components, key=len, reverse=True)

    def _is_strong_component_edge(
        self,
        similarity: AICandidateInputSimilarity,
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> bool:
        left = candidate_by_id[similarity.left_candidate_id]
        right = candidate_by_id[similarity.right_candidate_id]
        if similarity.relation_type in self.MERGE_RELATION_TYPES:
            return not (
                self._is_hub_candidate(left, [similarity])
                or self._is_hub_candidate(right, [similarity])
                or self._is_leaf_candidate(left, [similarity])
                or self._is_leaf_candidate(right, [similarity])
            )
        if similarity.relation_type == "parent_child_candidate":
            return True
        if similarity.relation_type == "granularity_candidate":
            return not (
                self._is_hub_candidate(left, [similarity])
                or self._is_hub_candidate(right, [similarity])
                or self._is_leaf_candidate(left, [similarity])
                or self._is_leaf_candidate(right, [similarity])
            )
        if similarity.relation_type == "subspan_candidate":
            return not (
                self._is_hub_candidate(left, [similarity])
                or self._is_hub_candidate(right, [similarity])
                or self._is_leaf_candidate(left, [similarity])
                or self._is_leaf_candidate(right, [similarity])
                or (
                    self._is_short_surface(left.surface)
                    and self._is_short_surface(right.surface)
                )
            )
        return False

    def _subdivide_component(
        self,
        *,
        component: list[str],
        candidate_by_id: dict[str, AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
    ) -> list[list[str]]:
        max_component_size = min(self.MAX_SPLIT_COMPONENT_SIZE, self.max_candidates_per_input)
        if len(component) <= max_component_size:
            return [component]
        relevant_similarities = [
            similarity
            for similarity in similarities
            if similarity.left_candidate_id in component
            and similarity.right_candidate_id in component
        ]
        clusters: list[list[str]] = []
        remaining = self._sort_input_candidate_ids(component, candidate_by_id)
        while remaining:
            seed = remaining.pop(0)
            cluster = [seed]
            scored_neighbors = sorted(
                (
                    (
                        self._component_edge_score(seed, candidate_id, relevant_similarities),
                        candidate_id,
                    )
                    for candidate_id in remaining
                ),
                reverse=True,
            )
            for score, candidate_id in scored_neighbors:
                if len(cluster) >= max_component_size:
                    break
                if score <= 0.0:
                    continue
                cluster.append(candidate_id)
            remaining = [candidate_id for candidate_id in remaining if candidate_id not in cluster]
            clusters.append(self._sort_input_candidate_ids(cluster, candidate_by_id))
        return clusters

    @staticmethod
    def _component_edge_score(
        left_id: str,
        right_id: str,
        similarities: list[AICandidateInputSimilarity],
    ) -> float:
        for similarity in similarities:
            if {similarity.left_candidate_id, similarity.right_candidate_id} == {left_id, right_id}:
                return similarity.score
        return 0.0

    def _same_suggested_concept_id(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> bool:
        concept_ids = {
            candidate.suggested_concept_id
            for candidate in candidates
            if candidate.suggested_concept_id
        }
        return len(concept_ids) == 1 and len(candidates) > 1

    def _is_context_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        if self._is_protected_candidate(candidate) or self._is_manual_candidate(candidate):
            return False
        surface = candidate.surface.strip()
        warning_set = set(candidate.warnings)
        role_set = set(candidate.roles)
        if self._is_context_blocklisted_surface(surface):
            return True
        if warning_set & self.CONTEXT_WARNING_LABELS:
            return True
        if role_set and role_set <= self.CONTEXT_ROLE_SET:
            return True
        if candidate.suggested_type != "action" and self._looks_like_verb(surface):
            return True
        return False

    def _is_context_singleton_candidate(
        self,
        candidate: AICandidateInputCandidate,
    ) -> bool:
        return self._is_context_candidate(
            candidate
        ) and not self._is_weak_subspan_fragment(candidate)

    def _is_suppressible_singleton_candidate(
        self,
        candidate: AICandidateInputCandidate,
    ) -> bool:
        surface = candidate.surface.strip()
        normalized_surface = self._surface_key(surface)
        warning_set = set(candidate.warnings)
        if self._is_manual_candidate(candidate):
            return False
        if normalized_surface in self.suppressed_terms:
            return True
        if self._is_weak_subspan_fragment(candidate):
            return True
        if candidate.suggested_type == "action" or self._looks_like_verb(surface):
            return True
        if warning_set & {
            "heading_sentence_candidate",
            "section_title_candidate",
            "long_heading_candidate",
            "long_phrase_candidate",
            "weak_candidate",
            "partial_candidate",
        }:
            return True
        if (
            "reference_derived_candidate" in warning_set
            and self._is_short_surface(surface)
        ):
            return True
        return not self._is_protected_candidate(candidate)

    def _is_weak_subspan_fragment(
        self,
        candidate: AICandidateInputCandidate,
    ) -> bool:
        warning_set = set(candidate.warnings)
        return (
            "weak_context_word" in warning_set
            and "subspan_candidate" in warning_set
            and self._is_short_surface(candidate.surface)
        )

    def _requires_manual_singleton_review(
        self,
        candidate: AICandidateInputCandidate,
    ) -> bool:
        warning_set = set(candidate.warnings)
        surface = candidate.surface.strip()
        if self._is_manual_candidate(candidate):
            return True
        if "needs_human_review" in warning_set:
            return True
        if candidate.suggested_type in {"entity", "concept", ""} and len(surface) <= 4:
            return True
        if len(candidate.roles) >= 2 and {"rule", "context"} <= set(candidate.roles):
            return True
        if (
            "partial_candidate" in warning_set
            and "reference_derived_candidate" in warning_set
        ):
            return True
        return False

    def _is_low_confidence_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        if self._is_protected_candidate(candidate):
            return False
        priority = candidate.review_priority or 0
        confidence = candidate.confidence if candidate.confidence is not None else 1.0
        return (
            priority <= 0
            or confidence < self.LOW_CONFIDENCE_THRESHOLD
            or "needs_human_review" in candidate.warnings
        )

    def _is_protected_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        surface = candidate.surface.strip()
        if not surface or candidate.suggested_type == "action" or self._looks_like_verb(surface):
            return False
        if self._is_manual_candidate(candidate):
            return False
        if self._is_explicitly_protected_surface(surface):
            return True
        if self._is_context_blocklisted_surface(surface):
            return False
        priority = candidate.review_priority or 0
        confidence = candidate.confidence if candidate.confidence is not None else 1.0
        if priority < self.PROTECTED_REVIEW_PRIORITY_THRESHOLD:
            return False
        if confidence < self.PROTECTED_CONFIDENCE_THRESHOLD:
            return False
        warning_set = set(candidate.warnings)
        if warning_set & self.SPLIT_WARNING_LABELS:
            return True
        if (
            candidate.parent_candidate_id
            or candidate.candidate_relation in self.SPLIT_CANDIDATE_RELATIONS
        ):
            return True
        if any(surface.startswith(prefix) for prefix in self.PROTECTED_VENDOR_PREFIXES):
            return True
        if " " in surface or "_" in surface:
            return True
        if any(char.isupper() for char in surface[1:]):
            return True
        return len(surface) >= 6

    def _is_manual_candidate(self, candidate: AICandidateInputCandidate) -> bool:
        return self._surface_key(candidate.surface) in self.manual_terms

    def _is_explicitly_protected_surface(self, surface: str) -> bool:
        normalized = surface.strip()
        return normalized in (
            self.protected_phrases
            | self.protected_singleton_terms
            | self.contextual_protected_terms
        )

    def _is_context_blocklisted_surface(self, surface: str) -> bool:
        normalized = surface.strip()
        return (
            normalized in self.CONTEXT_SURFACE_BLOCKLIST
            or normalized in self.contextual_merge_blocklist
            or self._surface_key(surface) in self.context_terms
        )

    def _is_hub_blocklisted_surface(self, surface: str) -> bool:
        normalized = surface.strip()
        return normalized in self.HUB_SURFACE_BLOCKLIST or (
            normalized in self.contextual_merge_blocklist
        )

    def _protected_fallback_queue(
        self,
        *,
        candidates: list[AICandidateInputCandidate],
        relation_types: set[str],
    ) -> tuple[Literal["merge", "split"], str, list[str]] | None:
        if not candidates or not any(
            self._is_protected_candidate(candidate) for candidate in candidates
        ):
            return None
        if self._same_suggested_concept_id(candidates):
            return (
                "merge",
                "protected_same_suggested_concept_id",
                ["重要な技術語のため manual 直行せず merge queue で保持した。"],
            )
        if (
            relation_types & self.SPLIT_RELATION_TYPES
            or any(
                candidate.parent_candidate_id
                or candidate.candidate_relation in self.SPLIT_CANDIDATE_RELATIONS
                or set(candidate.warnings) & self.SPLIT_WARNING_LABELS
                for candidate in candidates
            )
        ):
            return (
                "split",
                "protected_structural_candidate",
                ["重要な技術語のため manual 直行せず split queue で保持した。"],
            )
        if len(candidates) > 1 and self._shared_surface_token(candidates):
            return (
                "split",
                "protected_surface_family",
                ["重要な技術語の候補群のため manual 直行せず split queue で保持した。"],
            )
        return None

    def _shared_surface_token(
        self,
        candidates: list[AICandidateInputCandidate],
    ) -> bool:
        token_sets = [
            set(candidate.surface.split())
            for candidate in candidates
            if candidate.surface
        ]
        if len(token_sets) < 2:
            return False
        shared = set.intersection(*token_sets)
        return bool(shared)

    @staticmethod
    def _looks_like_verb(surface: str) -> bool:
        return surface.endswith(("する", "した", "して", "される"))

    @staticmethod
    def _candidate_relation_types(
        candidate_id: str,
        similarities: list[AICandidateInputSimilarity],
    ) -> set[str]:
        return {
            similarity.relation_type
            for similarity in similarities
            if similarity.left_candidate_id == candidate_id
            or similarity.right_candidate_id == candidate_id
        }

    @staticmethod
    def _is_short_surface(surface: str) -> bool:
        stripped = surface.strip()
        return len(stripped) <= 4 and " " not in stripped

    @staticmethod
    def _sort_input_candidate_ids(
        candidate_ids: Iterable[str],
        candidate_by_id: dict[str, AICandidateInputCandidate],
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
                    item.review_priority or 0,
                    item.confidence or 0.0,
                    item.surface,
                ),
                reverse=True,
            )
        ]

    def _merge_reason(
        self,
        candidates: list[AICandidateInputCandidate],
        relation_types: set[str],
    ) -> str:
        if "alias_candidate" in relation_types:
            return "alias_relation"
        if "same_surface" in relation_types:
            return "same_surface_variant"
        if self._same_suggested_concept_id(candidates):
            return "same_suggested_concept_id"
        return "merge_candidate"

    def _split_reason(
        self,
        candidates: list[AICandidateInputCandidate],
        relation_types: set[str],
        warnings: set[str],
    ) -> str:
        if "subspan_candidate" in relation_types or "subspan_candidate" in warnings:
            return "subspan_candidate"
        if "granularity_candidate" in relation_types or "granularity_candidate" in warnings:
            return "granularity_candidate"
        if any(candidate.parent_candidate_id for candidate in candidates):
            return "parent_child_candidate"
        return "parent_child_candidate"

    def _context_reason(
        self,
        candidates: list[AICandidateInputCandidate],
        relation_types: set[str],
        warnings: set[str],
    ) -> str:
        if "related_context_candidate" in relation_types or "related_context_candidate" in warnings:
            return "related_context_candidate"
        if any(
            candidate.surface in self.CONTEXT_SURFACE_BLOCKLIST
            or self._surface_key(candidate.surface) in self.context_terms
            for candidate in candidates
        ):
            return "generic_context_word"
        return "context_role"

    def _manual_reason(
        self,
        *,
        candidates: list[AICandidateInputCandidate],
        similarities: list[AICandidateInputSimilarity],
        max_review_priority: int,
    ) -> tuple[str, str]:
        if len(candidates) <= 1:
            return (
                "single_candidate_manual_review",
                "単独候補のため LLM ではなく人間確認へ回す。",
            )
        strong_similarities = [
            item for item in similarities if item.relation_type in self.STRONG_RELATION_TYPES
        ]
        if not similarities:
            return (
                "no_similarity_manual_review",
                "類似関係がないため LLM 整理対象から外す。",
            )
        if not strong_similarities:
            return (
                "weak_similarity_manual_review",
                "related_context のみなど弱い関係しかないため人間確認へ回す。",
            )
        if max_review_priority < self.LOW_PRIORITY_THRESHOLD:
            return (
                "low_priority_manual_review",
                "優先度が低く LLM 整理益が小さいため人間確認へ回す。",
            )
        return ("llm_review_candidate", "複数候補の整理判断が必要。")

    def _build_manual_review_item(
        self,
        batch_summary: BatchSummary,
    ) -> AICandidateManualReviewItem:
        group_id = batch_summary["group_id"]
        queue_type = (
            batch_summary["queue_type"]
            if batch_summary["queue_type"] in {"context", "manual", "suppressed", "singleton"}
            else "manual"
        )
        item_queue_type = cast(
            Literal["context", "manual", "suppressed", "singleton"],
            queue_type,
        )
        return AICandidateManualReviewItem(
            review_item_id=f"AIMR-{str(batch_summary['group_id'] or 'UNGROUPED')}",
            group_id=group_id,
            candidate_ids=batch_summary["candidate_ids"],
            candidates=[
                candidate.model_copy(
                    update={
                        "queue_type": item_queue_type,
                        "queue_reason": batch_summary["queue_reason"],
                        "queue_notes": list(batch_summary["queue_notes"]),
                    }
                )
                for candidate in batch_summary["candidates"]
            ],
            similarities=batch_summary["similarities"],
            context_hints=batch_summary["context_hints"],
            queue_type=item_queue_type,
            queue_reason=batch_summary["queue_reason"],
            queue_notes=list(batch_summary["queue_notes"]),
            source_summary=batch_summary["source_summary"],
            reason_code=batch_summary["reason_code"],
            reason_message=batch_summary["reason_message"],
            suggested_types=batch_summary["suggested_types"],
            relation_types=batch_summary["relation_types"],
            max_review_priority=batch_summary["max_review_priority"],
        )

    def _build_skipped_item(
        self,
        batch_summary: BatchSummary,
    ) -> AICandidateReviewSkippedItem:
        group_id = batch_summary["group_id"]
        candidate_ids = batch_summary["candidate_ids"]
        candidates = batch_summary["candidates"]
        return AICandidateReviewSkippedItem(
            skipped_item_id=f"AISK-{str(batch_summary['group_id'] or 'UNGROUPED')}",
            group_id=group_id,
            candidate_ids=candidate_ids,
            candidate_surfaces=[candidate.surface for candidate in candidates],
            queue_type=batch_summary["queue_type"],
            queue_reason=batch_summary["queue_reason"],
            queue_notes=list(batch_summary["queue_notes"]),
            reason_code=batch_summary["reason_code"],
            reason_message=batch_summary["reason_message"],
            suggested_types=batch_summary["suggested_types"],
            relation_types=batch_summary["relation_types"],
            similarity_count=len(batch_summary["similarities"]),
            max_review_priority=batch_summary["max_review_priority"],
            context_hints=batch_summary["context_hints"],
        )

    def _build_excluded_candidate_skipped_items(
        self,
        *,
        group_id: str | None,
        candidate_ids: list[str],
        candidate_by_id: dict[str, ConceptCandidate],
        review_item_by_candidate_id: dict[str, BootstrapReviewItem],
    ) -> list[AICandidateReviewSkippedItem]:
        items: list[AICandidateReviewSkippedItem] = []
        for candidate_id in candidate_ids:
            candidate = candidate_by_id[candidate_id]
            review_item = review_item_by_candidate_id.get(candidate_id)
            items.append(
                AICandidateReviewSkippedItem(
                    skipped_item_id=f"AISK-{candidate_id}",
                    group_id=group_id,
                    candidate_ids=[candidate_id],
                    candidate_surfaces=[candidate.surface],
                    queue_type="context",
                    queue_reason="context_hint_only",
                    queue_notes=[
                        "heading/section 由来の長文候補のため context hint のみに残した。"
                    ],
                    reason_code="context_hint_only",
                    reason_message=(
                        "heading/section 由来の長文候補のため LLM candidates から除外し、"
                        "context hint のみに残す。"
                    ),
                    suggested_types=[candidate.suggested_type],
                    relation_types=[],
                    similarity_count=0,
                    max_review_priority=(
                        review_item.review_priority
                        if review_item is not None
                        else candidate.review_priority
                    ),
                    context_hints=[candidate.surface],
                )
            )
        return items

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
