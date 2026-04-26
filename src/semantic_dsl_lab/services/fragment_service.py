import re

from semantic_dsl_lab.models.fragment import (
    AnalysisFragment,
    ContextWindow,
    FragmentSplitDecision,
    RawFragment,
    Span,
)
from semantic_dsl_lab.models.profile import BaseProfile, DocumentProfile, FragmentRule


class FragmentService:
    """入力文を raw / analysis fragment に分ける service。"""

    @staticmethod
    def _trim_span(text: str, start: int, end: int) -> tuple[str, int, int]:
        """前後の空白を落としつつ span を補正する。"""
        segment = text[start:end]
        left_trimmed = len(segment) - len(segment.lstrip())
        right_trimmed = len(segment) - len(segment.rstrip())
        trimmed_start = start + left_trimmed
        trimmed_end = end - right_trimmed
        return text[trimmed_start:trimmed_end], trimmed_start, trimmed_end

    def _split_sentences(self, source_text: str) -> list[tuple[str, int, int]]:
        """句点単位で元文を sentence として切り出す。"""
        sentences: list[tuple[str, int, int]] = []
        for match in re.finditer(r"[^。]+。|[^。]+$", source_text):
            sentence, start, end = self._trim_span(source_text, match.start(), match.end())
            if sentence:
                sentences.append((sentence, start, end))
        return sentences

    @staticmethod
    def _resolve_fragment_rules(
        base_profile: BaseProfile,
        document_profile: DocumentProfile,
    ) -> list[FragmentRule]:
        """base と document の rule を優先度つきで並べる。"""
        active_rules = {rule.effect: rule for rule in base_profile.rules}
        for rule in document_profile.rules:
            if rule.action in {"add", "override"}:
                active_rules[rule.effect] = rule
            elif rule.action == "disable":
                active_rules.pop(rule.effect, None)
        return sorted(
            active_rules.values(),
            key=lambda rule: (rule.priority, -len(rule.pattern), rule.rule_id),
        )

    @staticmethod
    def _find_boundary_by_rule(text: str, rule: FragmentRule) -> int | None:
        """rule.pattern の一致終端を分割境界として返す。"""
        match = re.search(rule.pattern, text)
        if match is None:
            return None
        return match.end()

    def _find_clause_boundaries(
        self,
        text: str,
        rules: list[FragmentRule],
    ) -> list[FragmentSplitDecision]:
        """sentence 内で raw_fragment を切る位置と根拠を返す。"""
        decisions_by_boundary: dict[int, FragmentSplitDecision] = {}
        supported_effects = {
            "split_after_condition_clause",
            "split_as_exception",
            "split_as_state_condition",
        }

        for rule in rules:
            if rule.effect not in supported_effects:
                continue
            boundary = self._find_boundary_by_rule(text, rule)
            if boundary is None or not 0 < boundary < len(text):
                continue
            existing_decision = decisions_by_boundary.get(boundary)
            if existing_decision is None:
                decisions_by_boundary[boundary] = FragmentSplitDecision(
                    rule_id=rule.rule_id,
                    effect=rule.effect,
                    pattern=rule.pattern,
                    boundary=boundary,
                    priority=rule.priority,
                    confidence=rule.confidence,
                )

        return [decisions_by_boundary[boundary] for boundary in sorted(decisions_by_boundary)]

    def _split_sentence_to_raw_parts(
        self,
        sentence_text: str,
        sentence_start: int,
        rules: list[FragmentRule],
    ) -> tuple[list[tuple[str, int, int]], list[FragmentSplitDecision]]:
        """sentence を raw_fragment 候補へ再分割する。"""
        split_decisions = self._find_clause_boundaries(sentence_text, rules)
        if not split_decisions:
            return (
                [(sentence_text, sentence_start, sentence_start + len(sentence_text))],
                [],
            )

        raw_parts: list[tuple[str, int, int]] = []
        part_start = 0
        for decision in split_decisions:
            boundary = decision.boundary
            raw_parts.append(
                (
                    sentence_text[part_start:boundary],
                    sentence_start + part_start,
                    sentence_start + boundary,
                )
            )
            part_start = boundary

        raw_parts.append(
            (
                sentence_text[part_start:],
                sentence_start + part_start,
                sentence_start + len(sentence_text),
            )
        )
        return raw_parts, split_decisions

    def create_fragments(
        self,
        source_ref: str,
        source_text: str,
        base_profile: BaseProfile,
        document_profile: DocumentProfile,
    ) -> tuple[list[RawFragment], list[AnalysisFragment]]:
        """source_text を raw_fragment と analysis_fragment に分ける。"""
        raw_fragments: list[RawFragment] = []
        raw_groups: list[list[RawFragment]] = []
        fragment_rules = self._resolve_fragment_rules(base_profile, document_profile)
        sentences = self._split_sentences(source_text)

        raw_index = 1
        for sentence_index, (sentence_text, sentence_start, _) in enumerate(
            sentences,
            start=1,
        ):
            raw_parts, split_decisions = self._split_sentence_to_raw_parts(
                sentence_text,
                sentence_start,
                fragment_rules,
            )
            parent_fragment_id = (
                f"SENT-{sentence_index:03d}" if len(raw_parts) > 1 else None
            )
            group: list[RawFragment] = []

            for part_text, part_start, part_end in raw_parts:
                raw_fragment = RawFragment(
                    fragment_id=f"F-{raw_index:03d}",
                    source_ref=source_ref,
                    text=part_text,
                    span=Span(start=part_start, end=part_end),
                    document_profile_id=document_profile.profile_id,
                    base_profile_version=base_profile.version,
                    applied_rules=[rule.rule_id for rule in fragment_rules],
                    split_decisions=split_decisions,
                    parent_fragment_id=parent_fragment_id,
                    sequence=raw_index,
                )
                raw_fragments.append(raw_fragment)
                group.append(raw_fragment)
                raw_index += 1

            raw_groups.append(group)

        analysis_fragments: list[AnalysisFragment] = []
        for index, group in enumerate(raw_groups, start=1):
            analysis_fragments.append(
                AnalysisFragment(
                    fragment_id=f"AF-{index:03d}",
                    source_ref=source_ref,
                    text="".join(fragment.text for fragment in group),
                    raw_fragment_ids=[fragment.fragment_id for fragment in group],
                    context_window=ContextWindow(
                        prev_fragment_id=f"AF-{index - 1:03d}" if index > 1 else None,
                        next_fragment_id=(
                            f"AF-{index + 1:03d}" if index < len(raw_groups) else None
                        ),
                    ),
                )
            )

        return raw_fragments, analysis_fragments
