import re
from collections import OrderedDict
from dataclasses import dataclass

from semantic_dsl_lab.models.bootstrap import ResultCandidate
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.result_type import ResultType
from semantic_dsl_lab.services.normalization_service import NormalizationService


@dataclass(frozen=True)
class ResultPhraseSpec:
    canonical: str
    variants: tuple[str, ...]
    result_id: str


@dataclass
class ResultCandidateRecord:
    surface: str
    normalization_cluster_id: str | None
    suggested_result_id: str
    aliases: list[str]
    source_fragment_ids: list[str]
    source_block_ids: list[str]
    evidence: list[str]


class ResultCandidateExtractor:
    """実文から result 候補を抽出する。"""

    RESULT_SPECS: tuple[ResultPhraseSpec, ...] = (
        ResultPhraseSpec(
            canonical="leaked",
            variants=("leaked", "leak", "漏えい", "流出"),
            result_id="RESULT_LEAKED",
        ),
        ResultPhraseSpec(
            canonical="exposed",
            variants=("exposed", "exposure", "公開された"),
            result_id="RESULT_EXPOSED",
        ),
        ResultPhraseSpec(
            canonical="revoked",
            variants=("revoked", "取り消された", "失効した"),
            result_id="RESULT_REVOKED",
        ),
        ResultPhraseSpec(
            canonical="compromised",
            variants=("compromised", "侵害された"),
            result_id="RESULT_COMPROMISED",
        ),
    )

    @staticmethod
    def _normalize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    def __init__(self, normalization_service: NormalizationService | None = None) -> None:
        self.normalization_service = normalization_service or NormalizationService()

    @classmethod
    def _matches_variant(cls, text: str, variant: str) -> bool:
        if re.search(r"[A-Za-z]", variant):
            return re.search(rf"(?i)\b{re.escape(variant)}\b", text) is not None
        return variant in text

    def extract(
        self,
        analysis_fragments: list[AnalysisFragment],
        existing_results: list[ResultType],
    ) -> list[ResultCandidate]:
        """既知 result にない outcome 表現を draft 候補化する。"""
        known_surfaces = {
            self._normalize_surface(expanded_surface)
            for result in existing_results
            for expanded_surface in self.normalization_service.expand_aliases(
                [result.canonical_name, *result.aliases],
                "result",
            )
        }
        aggregated: OrderedDict[str, ResultCandidateRecord] = OrderedDict()

        for fragment in analysis_fragments:
            for spec in self.RESULT_SPECS:
                canonical = self.normalization_service.normalize_surface(spec.canonical, "result")
                normalization_cluster_id = self.normalization_service.cluster_id_for_surface(
                    canonical,
                    "result",
                )
                aggregate_key = normalization_cluster_id or self._normalize_surface(canonical)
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
                    aggregate_key,
                    ResultCandidateRecord(
                        surface=canonical,
                        normalization_cluster_id=normalization_cluster_id,
                        suggested_result_id=spec.result_id,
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

        candidates: list[ResultCandidate] = []
        for index, record in enumerate(aggregated.values(), start=1):
            candidates.append(
                ResultCandidate(
                    candidate_id=f"RC-{index:03d}",
                    surface=record.surface,
                    normalization_cluster_id=record.normalization_cluster_id,
                    suggested_result_id=record.suggested_result_id,
                    aliases=list(record.aliases),
                    source_fragment_ids=list(record.source_fragment_ids),
                    source_block_ids=list(record.source_block_ids),
                    evidence=list(record.evidence),
                    confidence=min(0.3 + 0.1 * len(record.source_fragment_ids), 0.7),
                    review_priority=min(
                        100,
                        24
                        + len(record.source_fragment_ids) * 12
                        + len(record.aliases) * 4
                        + len(record.evidence) * 3,
                    ),
                )
            )
        return candidates
