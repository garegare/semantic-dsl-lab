from __future__ import annotations

from typing import cast

from semantic_dsl_lab.models.bootstrap import AICandidateSuggestionBatch, ConceptCandidate
from semantic_dsl_lab.models.concept import ConceptType
from semantic_dsl_lab.models.concept_registry import (
    ConceptRegistry,
    RegistryConcept,
    RegistryRelationType,
)
from semantic_dsl_lab.models.registry_patch import RegistryPatch
from semantic_dsl_lab.services.normalization_service import NormalizationService


class RegistryPatchGeneratorService:
    """approved suggestion から RegistryPatch を組み立てる service。"""

    def __init__(self) -> None:
        self.normalization_service = NormalizationService()

    def generate(
        self,
        suggestion_batches: list[AICandidateSuggestionBatch],
        registry: ConceptRegistry,
        concept_candidates: list[ConceptCandidate] | None = None,
    ) -> list[RegistryPatch]:
        patches: list[RegistryPatch] = []
        patch_index = 1
        candidate_by_id = {
            candidate.candidate_id: candidate for candidate in (concept_candidates or [])
        }
        for batch in suggestion_batches:
            for suggestion in batch.suggestions:
                if suggestion.status not in {"approved", "edited"}:
                    continue
                existing = self._find_existing_concept(
                    registry,
                    concept_id=suggestion.representative_concept_id,
                    canonical_name=suggestion.canonical_name,
                    aliases=suggestion.aliases,
                )
                if suggestion.suggestion_type in {"concept_group", "concept_alias"}:
                    if existing is None:
                        patches.append(
                            RegistryPatch(
                                patch_id=f"CRP-{patch_index:04d}",
                                action="create_concept",
                                concept_id=suggestion.representative_concept_id,
                                canonical_name=suggestion.canonical_name,
                                type=cast(ConceptType, suggestion.type),
                                aliases=self._dedupe_aliases(
                                    [*suggestion.aliases, suggestion.canonical_name]
                                ),
                                source_candidate_ids=list(suggestion.source_candidate_ids),
                                source_refs=list(suggestion.evidence),
                                reason="generated_from_approved_suggestion",
                                status="approved",
                            )
                        )
                        patch_index += 1
                        continue
                    new_aliases = [
                        alias
                        for alias in self._dedupe_aliases(
                            [suggestion.canonical_name, *suggestion.aliases]
                        )
                        if self._normalize(alias)
                        not in {
                            self._normalize(existing.canonical_name),
                            *[self._normalize(item) for item in existing.aliases],
                        }
                    ]
                    if new_aliases:
                        patches.append(
                            RegistryPatch(
                                patch_id=f"CRP-{patch_index:04d}",
                                action="add_alias",
                                concept_id=existing.concept_id,
                                aliases=new_aliases,
                                source_candidate_ids=list(suggestion.source_candidate_ids),
                                source_refs=list(suggestion.evidence),
                                reason="generated_from_approved_suggestion",
                                status="approved",
                            )
                        )
                        patch_index += 1
                elif suggestion.suggestion_type == "concept_split":
                    representative_concept_id = (
                        existing.concept_id
                        if existing is not None
                        else suggestion.representative_concept_id
                    )
                    if existing is None:
                        patches.append(
                            RegistryPatch(
                                patch_id=f"CRP-{patch_index:04d}",
                                action="create_concept",
                                concept_id=representative_concept_id,
                                canonical_name=suggestion.canonical_name,
                                type=cast(ConceptType, suggestion.type),
                                aliases=self._dedupe_aliases(suggestion.aliases),
                                source_candidate_ids=list(suggestion.source_candidate_ids),
                                source_refs=list(suggestion.evidence),
                                reason="generated_from_split_representative",
                                status="approved",
                            )
                        )
                        patch_index += 1
                    for separate_candidate_id in suggestion.separate_candidate_ids:
                        separate_candidate = candidate_by_id.get(separate_candidate_id)
                        if separate_candidate is None:
                            continue
                        separate_existing = self._find_existing_concept(
                            registry,
                            concept_id=separate_candidate.suggested_concept_id,
                            canonical_name=separate_candidate.surface,
                            aliases=separate_candidate.aliases,
                        )
                        separate_concept_id = (
                            separate_existing.concept_id
                            if separate_existing is not None
                            else separate_candidate.suggested_concept_id
                        )
                        if separate_existing is None:
                            patches.append(
                                RegistryPatch(
                                    patch_id=f"CRP-{patch_index:04d}",
                                    action="create_concept",
                                    concept_id=separate_concept_id,
                                    canonical_name=separate_candidate.surface,
                                    type=cast(ConceptType, separate_candidate.suggested_type),
                                    aliases=self._dedupe_aliases(separate_candidate.aliases),
                                    source_candidate_ids=[separate_candidate.candidate_id],
                                    source_refs=list(separate_candidate.evidence),
                                    reason="generated_from_split_separate_candidate",
                                    status="approved",
                                )
                            )
                            patch_index += 1
                        relation_type: RegistryRelationType = (
                            "parent_child"
                            if separate_candidate.parent_candidate_id
                            in set(suggestion.source_candidate_ids)
                            else "related"
                        )
                        patches.append(
                            RegistryPatch(
                                patch_id=f"CRP-{patch_index:04d}",
                                action="add_relation",
                                left_concept_id=representative_concept_id,
                                right_concept_id=separate_concept_id,
                                relation_type=relation_type,
                                source_candidate_ids=[
                                    *suggestion.source_candidate_ids,
                                    separate_candidate.candidate_id,
                                ],
                                source_refs=list(
                                    dict.fromkeys(
                                        [*suggestion.evidence, *separate_candidate.evidence]
                                    )
                                ),
                                reason="generated_from_concept_split",
                                status="approved",
                            )
                        )
                        patch_index += 1
                elif self._is_not_alias_suggestion(suggestion.review_notes):
                    representative_concept_id = (
                        existing.concept_id
                        if existing is not None
                        else suggestion.representative_concept_id
                    )
                    for separate_candidate_id in suggestion.separate_candidate_ids:
                        separate_candidate = candidate_by_id.get(separate_candidate_id)
                        if separate_candidate is None:
                            continue
                        separate_existing = self._find_existing_concept(
                            registry,
                            concept_id=separate_candidate.suggested_concept_id,
                            canonical_name=separate_candidate.surface,
                            aliases=separate_candidate.aliases,
                        )
                        separate_concept_id = (
                            separate_existing.concept_id
                            if separate_existing is not None
                            else separate_candidate.suggested_concept_id
                        )
                        if separate_existing is None:
                            patches.append(
                                RegistryPatch(
                                    patch_id=f"CRP-{patch_index:04d}",
                                    action="create_concept",
                                    concept_id=separate_concept_id,
                                    canonical_name=separate_candidate.surface,
                                    type=cast(ConceptType, separate_candidate.suggested_type),
                                    aliases=self._dedupe_aliases(separate_candidate.aliases),
                                    source_candidate_ids=[separate_candidate.candidate_id],
                                    source_refs=list(separate_candidate.evidence),
                                    reason="generated_from_product_conflict_separate_candidate",
                                    status="approved",
                                )
                            )
                            patch_index += 1
                        patches.append(
                            RegistryPatch(
                                patch_id=f"CRP-{patch_index:04d}",
                                action="add_relation",
                                left_concept_id=representative_concept_id,
                                right_concept_id=separate_concept_id,
                                relation_type="not_alias",
                                source_candidate_ids=[
                                    *suggestion.source_candidate_ids,
                                    separate_candidate.candidate_id,
                                ],
                                source_refs=list(
                                    dict.fromkeys(
                                        [*suggestion.evidence, *separate_candidate.evidence]
                                    )
                                ),
                                reason="different_vendor_product",
                                status="approved",
                            )
                        )
                        patch_index += 1
                        patches.append(
                            RegistryPatch(
                                patch_id=f"CRP-{patch_index:04d}",
                                action="add_merge_block",
                                left_concept_id=representative_concept_id,
                                right_concept_id=separate_concept_id,
                                source_candidate_ids=[
                                    *suggestion.source_candidate_ids,
                                    separate_candidate.candidate_id,
                                ],
                                source_refs=list(
                                    dict.fromkeys(
                                        [*suggestion.evidence, *separate_candidate.evidence]
                                    )
                                ),
                                reason="different_vendor_product",
                                status="approved",
                            )
                        )
                        patch_index += 1
        return patches

    def _find_existing_concept(
        self,
        registry: ConceptRegistry,
        *,
        concept_id: str,
        canonical_name: str,
        aliases: list[str],
    ) -> RegistryConcept | None:
        normalized_terms = {
            self._normalize(term)
            for term in [canonical_name, *aliases]
            if term.strip()
        }
        for concept in registry.concepts:
            if concept.status != "active":
                continue
            if concept.concept_id == concept_id:
                return concept
            current_terms = {
                self._normalize(term)
                for term in [concept.canonical_name, *concept.aliases]
                if term.strip()
            }
            if normalized_terms & current_terms:
                return concept
        return None

    @staticmethod
    def _dedupe_aliases(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value.strip() for value in values if value and value.strip()))

    def _normalize(self, value: str) -> str:
        expanded = self.normalization_service.expand_aliases([value], "concept")
        return expanded[0] if expanded else value.strip().lower()

    @staticmethod
    def _is_not_alias_suggestion(review_notes: list[str]) -> bool:
        joined = "\n".join(note.lower() for note in review_notes)
        return any(
            token in joined
            for token in (
                "not_alias",
                "not alias",
                "別概念",
                "同一概念にしない",
                "product",
                "vendor",
                "別製品",
            )
        )
