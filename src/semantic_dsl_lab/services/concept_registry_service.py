from __future__ import annotations

from datetime import date

from semantic_dsl_lab.models.concept_registry import (
    ConceptRegistry,
    RegistryConcept,
    RegistryMergeBlock,
    RegistryRelation,
)
from semantic_dsl_lab.models.registry_patch import RegistryPatch
from semantic_dsl_lab.services.normalization_service import NormalizationService


class ConceptRegistryService:
    """Registry patch の validate / apply を担う service。"""

    def __init__(self) -> None:
        self.normalization_service = NormalizationService()

    def validate_registry(self, registry: ConceptRegistry) -> list[str]:
        errors: list[str] = []
        seen_ids: set[str] = set()
        concept_ids = {concept.concept_id for concept in registry.concepts}
        active_aliases: dict[str, str] = {}
        active_names: dict[str, str] = {}
        for concept in registry.concepts:
            if concept.concept_id in seen_ids:
                errors.append(f"duplicate_concept_id:{concept.concept_id}")
            seen_ids.add(concept.concept_id)
            if not concept.canonical_name.strip():
                errors.append(f"empty_canonical_name:{concept.concept_id}")
            if concept.status != "active":
                continue
            canonical_key = self._normalize_term(concept.canonical_name)
            if canonical_key in active_names and active_names[canonical_key] != concept.concept_id:
                errors.append(
                    f"duplicate_active_canonical_name:{concept.canonical_name}:{concept.concept_id}"
                )
            active_names[canonical_key] = concept.concept_id
            for alias in self._normalized_aliases(concept):
                owner = active_aliases.get(alias)
                if owner is not None and owner != concept.concept_id:
                    errors.append(
                        f"duplicate_active_alias:{alias}:{owner}:{concept.concept_id}"
                    )
                active_aliases[alias] = concept.concept_id

        alias_sets = {
            concept.concept_id: self._normalized_aliases(concept) for concept in registry.concepts
        }
        for relation in registry.relations:
            if (
                relation.left_concept_id not in concept_ids
                or relation.right_concept_id not in concept_ids
            ):
                errors.append(
                    "unknown_relation_endpoint:"
                    f"{relation.left_concept_id}:{relation.right_concept_id}"
                )
            if relation.left_concept_id == relation.right_concept_id:
                errors.append(f"self_relation:{relation.left_concept_id}")
            if relation.relation_type != "not_alias":
                continue
            left_aliases = alias_sets.get(relation.left_concept_id, set())
            right_aliases = alias_sets.get(relation.right_concept_id, set())
            overlap = left_aliases & right_aliases
            if overlap:
                errors.append(
                    "not_alias_conflicts_with_aliases:"
                    f"{relation.left_concept_id}:{relation.right_concept_id}:{sorted(overlap)[0]}"
                )
        for merge_block in registry.merge_blocks:
            if (
                merge_block.left_concept_id not in concept_ids
                or merge_block.right_concept_id not in concept_ids
            ):
                errors.append(
                    "unknown_merge_block_endpoint:"
                    f"{merge_block.left_concept_id}:{merge_block.right_concept_id}"
                )
            if merge_block.left_concept_id == merge_block.right_concept_id:
                errors.append(f"self_merge_block:{merge_block.left_concept_id}")
        return errors

    def validate_patches(
        self,
        registry: ConceptRegistry,
        patches: list[RegistryPatch],
    ) -> list[str]:
        errors: list[str] = []
        concept_ids = {concept.concept_id for concept in registry.concepts}
        for patch in patches:
            if patch.action == "create_concept":
                if not patch.concept_id:
                    errors.append(f"{patch.patch_id}:missing_concept_id")
                elif patch.concept_id in concept_ids:
                    errors.append(f"{patch.patch_id}:duplicate_concept_id:{patch.concept_id}")
                else:
                    concept_ids.add(patch.concept_id)
                if not (patch.canonical_name or "").strip():
                    errors.append(f"{patch.patch_id}:missing_canonical_name")
                if patch.type is None:
                    errors.append(f"{patch.patch_id}:missing_type")
            elif patch.action == "add_alias":
                if not patch.concept_id:
                    errors.append(f"{patch.patch_id}:missing_concept_id")
                elif patch.concept_id not in concept_ids:
                    errors.append(f"{patch.patch_id}:unknown_concept_id:{patch.concept_id}")
                if not patch.aliases:
                    errors.append(f"{patch.patch_id}:missing_aliases")
            elif patch.action == "add_relation":
                if not patch.left_concept_id or not patch.right_concept_id:
                    errors.append(f"{patch.patch_id}:missing_relation_endpoints")
                elif (
                    patch.left_concept_id not in concept_ids
                    or patch.right_concept_id not in concept_ids
                ):
                    errors.append(f"{patch.patch_id}:unknown_relation_endpoint")
                if not patch.relation_type:
                    errors.append(f"{patch.patch_id}:missing_relation_type")
            elif patch.action == "add_merge_block":
                if not patch.left_concept_id or not patch.right_concept_id:
                    errors.append(f"{patch.patch_id}:missing_merge_block_endpoints")
                elif (
                    patch.left_concept_id not in concept_ids
                    or patch.right_concept_id not in concept_ids
                ):
                    errors.append(f"{patch.patch_id}:unknown_merge_block_endpoint")
        return errors

    def apply_patches(
        self,
        registry: ConceptRegistry,
        patches: list[RegistryPatch],
        *,
        applied_on: str | None = None,
    ) -> ConceptRegistry:
        updated = registry.model_copy(deep=True)
        now = applied_on or date.today().isoformat()
        concept_by_id = {concept.concept_id: concept for concept in updated.concepts}
        for patch in patches:
            if patch.action == "create_concept":
                concept = RegistryConcept(
                    concept_id=patch.concept_id or "",
                    canonical_name=patch.canonical_name or "",
                    type=patch.type or "entity",
                    aliases=self._dedupe_terms(patch.aliases),
                    status="active",
                    description=patch.reason,
                    source_refs=self._dedupe_terms(patch.source_refs),
                    created_from=self._dedupe_terms(patch.source_candidate_ids),
                    updated_at=now,
                )
                updated.concepts.append(concept)
                concept_by_id[concept.concept_id] = concept
                continue
            if patch.action == "add_alias" and patch.concept_id in concept_by_id:
                concept = concept_by_id[patch.concept_id]
                concept.aliases = self._dedupe_terms([*concept.aliases, *patch.aliases])
                concept.source_refs = self._dedupe_terms([*concept.source_refs, *patch.source_refs])
                concept.updated_at = now
                continue
            if patch.action == "add_relation":
                relation = RegistryRelation(
                    left_concept_id=patch.left_concept_id or "",
                    right_concept_id=patch.right_concept_id or "",
                    relation_type=patch.relation_type or "related",
                    reason=patch.reason,
                )
                if relation not in updated.relations:
                    updated.relations.append(relation)
                continue
            if patch.action == "add_merge_block":
                merge_block = RegistryMergeBlock(
                    left_concept_id=patch.left_concept_id or "",
                    right_concept_id=patch.right_concept_id or "",
                    reason=patch.reason,
                )
                if merge_block not in updated.merge_blocks:
                    updated.merge_blocks.append(merge_block)
        return updated

    def _normalize_term(self, value: str) -> str:
        expanded = self.normalization_service.expand_aliases([value], "concept")
        return expanded[0] if expanded else value.strip().lower()

    def _normalized_aliases(self, concept: RegistryConcept) -> set[str]:
        terms = [concept.canonical_name, *concept.aliases]
        return {self._normalize_term(term) for term in terms if term.strip()}

    @staticmethod
    def _dedupe_terms(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value.strip() for value in values if value and value.strip()))
