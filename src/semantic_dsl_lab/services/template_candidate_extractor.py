import re
from collections import OrderedDict
from dataclasses import dataclass

from semantic_dsl_lab.models.bootstrap import ConceptCandidate, TemplateCandidate
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.services.normalization_service import NormalizationService


@dataclass(frozen=True)
class TemplateRuleSpec:
    pattern_text: str
    regex: str
    output_op: str
    required_slots: tuple[str, ...]


@dataclass
class TemplateCandidateRecord:
    pattern_text: str
    suggested_output_op: str
    required_slots: list[str]
    source_fragment_ids: list[str]
    evidence: list[str]
    concept_signal_count: int
    heading_signal_count: int


class TemplateCandidateExtractor:
    """fragment から template 候補を起こす。"""

    def __init__(self, normalization_service: NormalizationService | None = None) -> None:
        self.normalization_service = normalization_service or NormalizationService()

    TEMPLATE_RULES: tuple[TemplateRuleSpec, ...] = (
        TemplateRuleSpec(
            pattern_text="〜した場合は〜しないでください",
            regex=r".+(場合|とき|時|際).+しないでください",
            output_op="WHEN",
            required_slots=("event_action", "event_result", "actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="〜した場合は〜してください",
            regex=r".+(場合|とき|時|際).+してください",
            output_op="WHEN",
            required_slots=("event_action", "event_result", "actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="if ..., then ...",
            regex=r"(?is)^if .+",
            output_op="WHEN",
            required_slots=("event_action", "event_result", "actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="〜しないでください",
            regex=r".+しないでください",
            output_op="MUST_NOT",
            required_slots=("actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="^Do not .+",
            regex=r"(?i)^do not .+",
            output_op="MUST_NOT",
            required_slots=("actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="〜してください",
            regex=r".+してください",
            output_op="SHALL",
            required_slots=("actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="^You must .+",
            regex=r"(?i)^(you )?must .+",
            output_op="SHALL",
            required_slots=("actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="〜する必要があります",
            regex=r".+する必要があります",
            output_op="SHALL",
            required_slots=("actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="〜を必要とする",
            regex=r".+を必要とする",
            output_op="SHALL",
            required_slots=("actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="^You should .+",
            regex=r"(?i)^(you )?should .+",
            output_op="SHOULD",
            required_slots=("actor", "action", "object"),
        ),
        TemplateRuleSpec(
            pattern_text="〜することをおすすめします",
            regex=r".+(おすすめします|推奨します)",
            output_op="SHOULD",
            required_slots=("actor", "action", "object"),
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

    @staticmethod
    def _append_slot(record: TemplateCandidateRecord, slot: str) -> None:
        if slot not in record.required_slots:
            record.required_slots.append(slot)

    def _has_bridge_result(self, concepts: list[ConceptCandidate]) -> bool:
        for candidate in concepts:
            cluster = self.normalization_service.get_cluster(candidate.normalization_cluster_id)
            if cluster is not None and cluster.result_canonical is not None:
                return True
        return False

    def extract(
        self,
        analysis_fragments: list[AnalysisFragment],
        concept_candidates: list[ConceptCandidate] | None = None,
    ) -> list[TemplateCandidate]:
        """surface pattern から template 候補を作る。"""
        aggregated: OrderedDict[tuple[str, str], TemplateCandidateRecord] = OrderedDict()
        concepts_by_fragment = self._concepts_by_fragment(concept_candidates)

        for fragment in analysis_fragments:
            fragment_concepts = concepts_by_fragment.get(fragment.fragment_id, [])
            for rule in self.TEMPLATE_RULES:
                if re.search(rule.regex, fragment.text) is None:
                    continue
                key = (rule.pattern_text, rule.output_op)
                record = aggregated.setdefault(
                    key,
                    TemplateCandidateRecord(
                        pattern_text=rule.pattern_text,
                        suggested_output_op=rule.output_op,
                        required_slots=list(rule.required_slots),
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
                if any("target" in concept.roles for concept in fragment_concepts):
                    self._append_slot(record, "target")
                    record.concept_signal_count += 1
                if rule.output_op == "WHEN" and any(
                    "event_source" in concept.roles for concept in fragment_concepts
                ):
                    self._append_slot(record, "event_source")
                    record.concept_signal_count += 1
                if rule.output_op == "WHEN" and self._has_bridge_result(fragment_concepts):
                    record.concept_signal_count += 1
                if any(concept.heading_paths for concept in fragment_concepts):
                    record.heading_signal_count += 1
                break

        candidates: list[TemplateCandidate] = []
        for index, record in enumerate(aggregated.values(), start=1):
            output_op = record.suggested_output_op
            candidates.append(
                TemplateCandidate(
                    candidate_id=f"TC-{index:03d}",
                    pattern_text=record.pattern_text,
                    suggested_template_id=f"T_DRAFT_{output_op}_{index:03d}",
                    suggested_output_op=output_op,
                    required_slots=list(record.required_slots),
                    source_fragment_ids=list(record.source_fragment_ids),
                    evidence=list(record.evidence),
                    confidence=min(
                        0.25
                        + 0.1 * len(record.source_fragment_ids)
                        + 0.03 * record.concept_signal_count
                        + 0.02 * record.heading_signal_count,
                        0.75,
                    ),
                    review_priority=min(
                        100,
                        26
                        + len(record.source_fragment_ids) * 10
                        + record.concept_signal_count * 5
                        + record.heading_signal_count * 4,
                    ),
                )
            )
        return candidates
