import re
from collections import OrderedDict
from dataclasses import dataclass

from semantic_dsl_lab.models.bootstrap import ConceptCandidate, ProfileRuleCandidate
from semantic_dsl_lab.models.document_block import DocumentBlock
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.services.normalization_service import NormalizationService


@dataclass(frozen=True)
class ProfileRuleSpec:
    pattern: str
    effect: str
    target_layer: str
    regex: str


@dataclass
class ProfileCandidateRecord:
    pattern: str
    effect: str
    target_layer: str
    source_fragment_ids: list[str]
    evidence: list[str]
    concept_signal_count: int = 0
    heading_signal_count: int = 0


class ProfileCandidateExtractor:
    """document_profile 向け rule 候補を抽出する。"""

    def __init__(self, normalization_service: NormalizationService | None = None) -> None:
        self.normalization_service = normalization_service or NormalizationService()

    FRAGMENT_RULES: tuple[ProfileRuleSpec, ...] = (
        ProfileRuleSpec(
            pattern=".+しないでください",
            effect="mark_as_prohibition",
            target_layer="analysis_fragment",
            regex=r".+しないでください",
        ),
        ProfileRuleSpec(
            pattern=".+してください",
            effect="mark_as_instruction",
            target_layer="analysis_fragment",
            regex=r".+してください",
        ),
        ProfileRuleSpec(
            pattern="^Do not .+",
            effect="mark_as_prohibition",
            target_layer="analysis_fragment",
            regex=r"(?i)^do not .+",
        ),
        ProfileRuleSpec(
            pattern="^You must .+",
            effect="mark_as_instruction",
            target_layer="analysis_fragment",
            regex=r"(?i)^(you )?must .+",
        ),
        ProfileRuleSpec(
            pattern="^You should .+",
            effect="mark_as_recommendation",
            target_layer="analysis_fragment",
            regex=r"(?i)^(you )?should .+",
        ),
        ProfileRuleSpec(
            pattern="^If .+",
            effect="mark_as_condition_clause",
            target_layer="analysis_fragment",
            regex=r"(?i)^if .+",
        ),
        ProfileRuleSpec(
            pattern=".+対象外とする",
            effect="mark_as_exception_clause",
            target_layer="analysis_fragment",
            regex=r".+対象外とする",
        ),
        ProfileRuleSpec(
            pattern=".+必要とする",
            effect="mark_as_requirement_clause",
            target_layer="analysis_fragment",
            regex=r".+必要とする",
        ),
        ProfileRuleSpec(
            pattern=".+必要があります",
            effect="mark_as_requirement_clause",
            target_layer="analysis_fragment",
            regex=r".+必要があります",
        ),
    )

    @staticmethod
    def _concepts_by_fragment(
        concept_candidates: list[ConceptCandidate] | None,
    ) -> dict[str, list[ConceptCandidate]]:
        mapping: dict[str, list[ConceptCandidate]] = {}
        for candidate in concept_candidates or []:
            for fragment_id in candidate.source_fragment_ids:
                mapping.setdefault(fragment_id, []).append(candidate)
        return mapping

    def _has_normalized_bridge(self, concepts: list[ConceptCandidate]) -> bool:
        for candidate in concepts:
            cluster = self.normalization_service.get_cluster(candidate.normalization_cluster_id)
            if cluster is None:
                continue
            if cluster.action_canonical or cluster.result_canonical:
                return True
        return False

    def extract(
        self,
        analysis_fragments: list[AnalysisFragment],
        document_blocks: list[DocumentBlock],
        concept_candidates: list[ConceptCandidate] | None = None,
    ) -> list[ProfileRuleCandidate]:
        """分割や文脈補助に使えそうな profile rule 候補を返す。"""
        aggregated: OrderedDict[tuple[str, str, str], ProfileCandidateRecord] = OrderedDict()
        concepts_by_fragment = self._concepts_by_fragment(concept_candidates)

        for fragment in analysis_fragments:
            fragment_concepts = concepts_by_fragment.get(fragment.fragment_id, [])
            for rule in self.FRAGMENT_RULES:
                if re.search(rule.regex, fragment.text) is None:
                    continue
                key = (rule.pattern, rule.effect, rule.target_layer)
                record = aggregated.setdefault(
                    key,
                    ProfileCandidateRecord(
                        pattern=rule.pattern,
                        effect=rule.effect,
                        target_layer=rule.target_layer,
                        source_fragment_ids=[],
                        evidence=[],
                        concept_signal_count=0,
                        heading_signal_count=0,
                    ),
                )
                if fragment.fragment_id not in record.source_fragment_ids:
                    record.source_fragment_ids.append(fragment.fragment_id)
                evidence = f"{fragment.fragment_id}:{fragment.text}"
                if evidence not in record.evidence:
                    record.evidence.append(evidence)
                if any(concept.roles for concept in fragment_concepts):
                    record.concept_signal_count += 1
                if self._has_normalized_bridge(fragment_concepts):
                    record.concept_signal_count += 1
                if any(concept.heading_paths for concept in fragment_concepts):
                    record.heading_signal_count += 1
                break

        if any(block.block_type == "note" for block in document_blocks):
            aggregated.setdefault(
                ("^>\\s?.+", "mark_as_note", "document_block"),
                ProfileCandidateRecord(
                    pattern="^>\\s?.+",
                    effect="mark_as_note",
                    target_layer="document_block",
                    source_fragment_ids=[],
                    evidence=["document_block:note"],
                ),
            )
        if any(block.block_type == "list_item" for block in document_blocks):
            aggregated.setdefault(
                (".+", "inherit_list_item_context", "analysis_fragment"),
                ProfileCandidateRecord(
                    pattern=".+",
                    effect="inherit_list_item_context",
                    target_layer="analysis_fragment",
                    source_fragment_ids=[],
                    evidence=["document_block:list_item"],
                ),
            )
        if any(block.heading_path for block in document_blocks if block.block_type != "heading"):
            aggregated.setdefault(
                (".+", "inherit_heading_context", "analysis_fragment"),
                ProfileCandidateRecord(
                    pattern=".+",
                    effect="inherit_heading_context",
                    target_layer="analysis_fragment",
                    source_fragment_ids=[],
                    evidence=["document_block:heading_path"],
                ),
            )

        candidates: list[ProfileRuleCandidate] = []
        for index, record in enumerate(aggregated.values(), start=1):
            candidates.append(
                ProfileRuleCandidate(
                    candidate_id=f"PC-{index:03d}",
                    pattern=record.pattern,
                    effect=record.effect,
                    target_layer=record.target_layer,
                    source_fragment_ids=list(record.source_fragment_ids),
                    evidence=list(record.evidence),
                    confidence=min(
                        0.25
                        + 0.1 * len(record.evidence)
                        + 0.03 * record.concept_signal_count
                        + 0.02 * record.heading_signal_count,
                        0.8,
                    ),
                    review_priority=min(
                        100,
                        24
                        + len(record.evidence) * 8
                        + record.concept_signal_count * 5
                        + record.heading_signal_count * 4,
                    ),
                )
            )
        return candidates
