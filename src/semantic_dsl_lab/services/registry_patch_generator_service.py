from __future__ import annotations

from typing import cast

from semantic_dsl_lab.models.bootstrap import AICandidateSuggestionBatch
from semantic_dsl_lab.models.concept import ConceptType
from semantic_dsl_lab.models.concept_registry import ConceptRegistry, RegistryConcept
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
    ) -> list[RegistryPatch]:
        patches: list[RegistryPatch] = []
        patch_index = 1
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
                    if existing is None:
                        patches.append(
                            RegistryPatch(
                                patch_id=f"CRP-{patch_index:04d}",
                                action="create_concept",
                                concept_id=suggestion.representative_concept_id,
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
