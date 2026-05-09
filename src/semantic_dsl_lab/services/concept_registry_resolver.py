from __future__ import annotations

import re
from typing import cast

from semantic_dsl_lab.models.bootstrap import ConceptCandidate
from semantic_dsl_lab.models.candidate_graph import CandidateGraph, ResolvedSlot
from semantic_dsl_lab.models.concept import ConceptType
from semantic_dsl_lab.models.concept_registry import (
    ConceptRegistry,
    RegistryConcept,
    RegistryMergeBlock,
    RegistryRelation,
    ResolvedConcept,
)
from semantic_dsl_lab.services.normalization_service import NormalizationService


class ConceptRegistryResolver:
    """Candidate / slot を Concept Registry に照合する service。"""

    def __init__(self) -> None:
        self.normalization_service = NormalizationService()

    def resolve_candidates(
        self,
        candidates: list[ConceptCandidate],
        registry: ConceptRegistry,
    ) -> list[ResolvedConcept]:
        return [
            self.resolve_candidate(candidate, registry)
            for candidate in candidates
        ]

    def resolve_candidate(
        self,
        candidate: ConceptCandidate,
        registry: ConceptRegistry,
    ) -> ResolvedConcept:
        concept, reason, confidence = self._match_registry_concept(
            registry,
            surface=candidate.surface,
            suggested_concept_id=candidate.suggested_concept_id,
            suggested_type=candidate.suggested_type,
        )
        if concept is None:
            resolved_concept_id = self._document_local_id(
                candidate.local_concept_id,
                candidate.surface,
                candidate.suggested_type,
            )
            blocked_by_merge_guard = reason == "blocked_by_merge_guard"
            return ResolvedConcept(
                candidate_id=candidate.candidate_id,
                surface=candidate.surface,
                local_concept_id=candidate.local_concept_id,
                resolved_concept_id=resolved_concept_id,
                resolution_reason=(
                    "blocked_by_merge_guard"
                    if blocked_by_merge_guard
                    else "unresolved_document_local"
                ),
                confidence=0.0,
                blocked_by_merge_guard=blocked_by_merge_guard,
            )
        return ResolvedConcept(
            candidate_id=candidate.candidate_id,
            surface=candidate.surface,
            local_concept_id=candidate.local_concept_id,
            resolved_concept_id=concept.concept_id,
            resolution_reason=reason,
            confidence=confidence,
        )

    def resolve_candidate_graph(
        self,
        candidate_graph: CandidateGraph,
        registry: ConceptRegistry,
    ) -> CandidateGraph:
        surface_by_concept_id: dict[str, str] = {}
        for node in candidate_graph.nodes:
            if node.concept_id and node.surface:
                surface_by_concept_id.setdefault(node.concept_id, node.surface)

        resolved_slots: list[ResolvedSlot] = []
        for slot in candidate_graph.resolved_slots:
            if not slot.value.startswith("C_"):
                resolved_slots.append(slot.model_copy(deep=True))
                continue
            surface = surface_by_concept_id.get(slot.value, slot.value)
            concept, reason, confidence = self._match_registry_concept(
                registry,
                surface=surface,
                suggested_concept_id=slot.value,
                suggested_type=None,
            )
            if concept is None:
                resolved_slots.append(slot.model_copy(deep=True))
                continue
            resolved_slots.append(
                slot.model_copy(
                    update={
                        "value": concept.concept_id,
                        "score": max(slot.score, confidence),
                        "evidence_refs": list(
                            dict.fromkeys(
                                [
                                    *slot.evidence_refs,
                                    f"concept_registry:{reason}:{surface}->{concept.concept_id}",
                                ]
                            )
                        ),
                    }
                )
            )
        return candidate_graph.model_copy(update={"resolved_slots": resolved_slots})

    def _match_registry_concept(
        self,
        registry: ConceptRegistry,
        *,
        surface: str,
        suggested_concept_id: str | None,
        suggested_type: str | None,
    ) -> tuple[RegistryConcept | None, str, float]:
        active_concepts = [concept for concept in registry.concepts if concept.status == "active"]
        normalized_surface = self._normalize_term(surface)
        exact_matches = [
            concept
            for concept in active_concepts
            if normalized_surface == self._normalize_term(concept.canonical_name)
            and (suggested_type is None or concept.type == cast(ConceptType, suggested_type))
        ]
        if exact_matches:
            surface_match = exact_matches[0]
            if (
                suggested_concept_id
                and suggested_concept_id != surface_match.concept_id
                and self._is_blocked_pair(
                    registry,
                    suggested_concept_id,
                    surface_match.concept_id,
                )
            ):
                return None, "blocked_by_merge_guard", 0.0
            return surface_match, "canonical_name_match", 0.99
        alias_matches = [
            concept
            for concept in active_concepts
            if normalized_surface in {self._normalize_term(alias) for alias in concept.aliases}
            and (suggested_type is None or concept.type == cast(ConceptType, suggested_type))
        ]
        if alias_matches:
            surface_match = alias_matches[0]
            if (
                suggested_concept_id
                and suggested_concept_id != surface_match.concept_id
                and self._is_blocked_pair(
                    registry,
                    suggested_concept_id,
                    surface_match.concept_id,
                )
            ):
                return None, "blocked_by_merge_guard", 0.0
            return surface_match, "alias_match", 0.98
        for concept in active_concepts:
            if concept.concept_id == suggested_concept_id:
                return concept, "concept_id_match", 1.0
        return None, "unresolved", 0.0

    def _normalize_term(self, value: str) -> str:
        expanded = self.normalization_service.expand_aliases([value], "concept")
        normalized = expanded[0] if expanded else value.strip().lower()
        return re.sub(r"\s+", "", normalized)

    @staticmethod
    def _document_local_id(
        local_concept_id: str | None,
        surface: str,
        suggested_type: str | None,
    ) -> str:
        if local_concept_id:
            if local_concept_id.startswith("DOC_LOCAL:"):
                return local_concept_id
            if local_concept_id.startswith("DOC_CONCEPT:"):
                return local_concept_id.replace("DOC_CONCEPT:", "DOC_LOCAL:", 1)
        normalized_surface = re.sub(r"\s+", " ", surface.strip())
        slug = re.sub(r"[^A-Z0-9]+", "_", normalized_surface.upper()).strip("_")
        type_prefix = re.sub(r"[^A-Z0-9]+", "_", (suggested_type or "CONCEPT").upper()).strip("_")
        if slug:
            return f"DOC_LOCAL:{type_prefix}_{slug[:24]}"
        return f"DOC_LOCAL:{type_prefix or 'UNRESOLVED'}"

    def _is_blocked_pair(
        self,
        registry: ConceptRegistry,
        left_concept_id: str,
        right_concept_id: str,
    ) -> bool:
        pair = frozenset((left_concept_id, right_concept_id))
        blocked_relations = [
            relation
            for relation in registry.relations
            if relation.relation_type == "not_alias"
        ]
        if any(pair == self._relation_pair(relation) for relation in blocked_relations):
            return True
        return any(pair == self._merge_block_pair(block) for block in registry.merge_blocks)

    @staticmethod
    def _relation_pair(relation: RegistryRelation) -> frozenset[str]:
        return frozenset((relation.left_concept_id, relation.right_concept_id))

    @staticmethod
    def _merge_block_pair(block: RegistryMergeBlock) -> frozenset[str]:
        return frozenset((block.left_concept_id, block.right_concept_id))
