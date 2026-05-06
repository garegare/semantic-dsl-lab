from __future__ import annotations

import re
from typing import cast

from semantic_dsl_lab.models.bootstrap import ConceptCandidate
from semantic_dsl_lab.models.candidate_graph import CandidateGraph, ResolvedSlot
from semantic_dsl_lab.models.concept import ConceptType
from semantic_dsl_lab.models.concept_registry import (
    ConceptRegistry,
    RegistryConcept,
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
                candidate.suggested_concept_id,
                candidate.surface,
            )
            return ResolvedConcept(
                candidate_id=candidate.candidate_id,
                surface=candidate.surface,
                resolved_concept_id=resolved_concept_id,
                resolution_reason="unresolved_document_local",
                confidence=0.0,
            )
        return ResolvedConcept(
            candidate_id=candidate.candidate_id,
            surface=candidate.surface,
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
        if suggested_concept_id:
            for concept in active_concepts:
                if concept.concept_id == suggested_concept_id:
                    return concept, "concept_id_match", 1.0
        normalized_surface = self._normalize_term(surface)
        for concept in active_concepts:
            if normalized_surface == self._normalize_term(concept.canonical_name):
                if suggested_type is None or concept.type == cast(ConceptType, suggested_type):
                    return concept, "canonical_name_match", 0.99
        for concept in active_concepts:
            aliases = {self._normalize_term(alias) for alias in concept.aliases}
            if normalized_surface in aliases and (
                suggested_type is None or concept.type == cast(ConceptType, suggested_type)
            ):
                return concept, "alias_match", 0.98
        return None, "unresolved", 0.0

    def _normalize_term(self, value: str) -> str:
        expanded = self.normalization_service.expand_aliases([value], "concept")
        normalized = expanded[0] if expanded else value.strip().lower()
        return re.sub(r"\s+", "", normalized)

    @staticmethod
    def _document_local_id(suggested_concept_id: str, surface: str) -> str:
        if suggested_concept_id.startswith("DOC_"):
            return suggested_concept_id
        if suggested_concept_id.startswith("C_AUTO_"):
            slug = re.sub(r"[^A-Z0-9]+", "_", suggested_concept_id.upper()).strip("_")
        else:
            slug = re.sub(r"[^A-Z0-9]+", "_", surface.upper()).strip("_")
        return f"DOC_LOCAL:{slug or 'UNRESOLVED'}"
