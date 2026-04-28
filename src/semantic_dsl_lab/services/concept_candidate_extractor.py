import re
from collections import OrderedDict
from dataclasses import dataclass

from semantic_dsl_lab.models.bootstrap import ConceptCandidate, ConceptSeedEntry
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.fragment import AnalysisFragment


@dataclass
class ConceptCandidateRecord:
    surface: str
    suggested_concept_id: str
    suggested_type: str
    aliases: list[str]
    source_fragment_ids: list[str]
    source_block_ids: list[str]
    evidence: list[str]


class ConceptCandidateExtractor:
    """実文から concept 候補を集約する。"""

    def __init__(self, concept_seed_entries: list[ConceptSeedEntry]) -> None:
        self.concept_seed_entries = concept_seed_entries

    @staticmethod
    def _normalize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @classmethod
    def _matches_variant(cls, text: str, variant: str) -> bool:
        if re.search(r"[A-Za-z]", variant):
            return re.search(rf"(?i)\b{re.escape(variant)}\b", text) is not None
        return variant in text

    def extract(
        self,
        analysis_fragments: list[AnalysisFragment],
        existing_concepts: list[Concept],
    ) -> list[ConceptCandidate]:
        """辞書未収載の surface を候補化する。"""
        known_concept_ids = {concept.concept_id for concept in existing_concepts}
        known_surfaces = {
            self._normalize_surface(surface)
            for concept in existing_concepts
            for surface in [concept.canonical_name, *concept.aliases]
        }
        aggregated: OrderedDict[str, ConceptCandidateRecord] = OrderedDict()

        for fragment in analysis_fragments:
            for spec in self.concept_seed_entries:
                canonical = spec.canonical
                if spec.concept_id in known_concept_ids:
                    continue
                if self._normalize_surface(canonical) in known_surfaces:
                    continue
                matched_variants = [
                    variant
                    for variant in spec.variants
                    if self._matches_variant(fragment.text, variant)
                ]
                if not matched_variants:
                    continue
                record = aggregated.setdefault(
                    canonical,
                    ConceptCandidateRecord(
                        surface=canonical,
                        suggested_concept_id=spec.concept_id,
                        suggested_type=spec.concept_type,
                        aliases=[],
                        source_fragment_ids=[],
                        source_block_ids=[],
                        evidence=[],
                    ),
                )
                for variant in matched_variants:
                    if variant != canonical and variant not in record.aliases:
                        record.aliases.append(variant)
                    if fragment.fragment_id not in record.source_fragment_ids:
                        record.source_fragment_ids.append(fragment.fragment_id)
                    for block_id in fragment.source_block_ids:
                        if block_id not in record.source_block_ids:
                            record.source_block_ids.append(block_id)
                    evidence = f"{fragment.fragment_id}:{variant}"
                    if evidence not in record.evidence:
                        record.evidence.append(evidence)

        candidates: list[ConceptCandidate] = []
        for index, record in enumerate(aggregated.values(), start=1):
            occurrence_count = len(record.source_fragment_ids)
            candidates.append(
                ConceptCandidate(
                    candidate_id=f"CC-{index:03d}",
                    surface=record.surface,
                    suggested_concept_id=record.suggested_concept_id,
                    suggested_type=record.suggested_type,
                    aliases=list(record.aliases),
                    source_fragment_ids=list(record.source_fragment_ids),
                    source_block_ids=list(record.source_block_ids),
                    evidence=list(record.evidence),
                    confidence=min(0.35 + 0.1 * occurrence_count, 0.75),
                )
            )
        return candidates
