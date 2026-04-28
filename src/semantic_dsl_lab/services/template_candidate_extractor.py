import re
from collections import OrderedDict
from dataclasses import dataclass

from semantic_dsl_lab.models.bootstrap import TemplateCandidate
from semantic_dsl_lab.models.fragment import AnalysisFragment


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


class TemplateCandidateExtractor:
    """fragment から template 候補を起こす。"""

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

    def extract(self, analysis_fragments: list[AnalysisFragment]) -> list[TemplateCandidate]:
        """surface pattern から template 候補を作る。"""
        aggregated: OrderedDict[tuple[str, str], TemplateCandidateRecord] = OrderedDict()

        for fragment in analysis_fragments:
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
                    ),
                )
                if fragment.fragment_id not in record.source_fragment_ids:
                    record.source_fragment_ids.append(fragment.fragment_id)
                evidence = f"{fragment.fragment_id}:{fragment.text}"
                if evidence not in record.evidence:
                    record.evidence.append(evidence)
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
                    confidence=min(0.25 + 0.1 * len(record.source_fragment_ids), 0.65),
                )
            )
        return candidates
