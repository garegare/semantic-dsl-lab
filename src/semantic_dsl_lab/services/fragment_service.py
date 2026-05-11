import re
from typing import Any, cast

from semantic_dsl_lab.models.document_block import DocumentBlock, DocumentParseResult
from semantic_dsl_lab.models.engine_policy import ClauseSplitRuleSet
from semantic_dsl_lab.models.fragment import (
    AnalysisFragment,
    ContextWindow,
    FragmentSplitDecision,
    RawFragment,
    Span,
)
from semantic_dsl_lab.models.profile import (
    BaseLayeredProfile,
    BaseProfile,
    EffectiveProfile,
    FragmentRule,
)
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository
from semantic_dsl_lab.services.fragment_identity_service import FragmentIdentityService


class FragmentService:
    """DocumentBlock から raw / analysis fragment を作る service。"""

    FRAGMENTABLE_BLOCK_TYPES = {
        "paragraph",
        "list_item",
        "table_cell",
        "note",
        "unknown",
    }
    SUPPORTED_FRAGMENT_EFFECTS = {
        "split_after_condition_clause",
        "split_as_exception",
        "split_as_state_condition",
    }
    CONDITION_TAIL_PATTERN = r"(場合|とき|時|際|なら)(、|は、|は)$"
    STATE_TAIL_PATTERN = r".+は(?:、)?$"
    EXCEPTION_TAIL_PATTERN = r"^ただし.+は(?:、)?$"
    EXCLUSION_TAIL_PATTERN = r".+(を除いて|を除き|除き)(、)?$"
    UNIT_START_PATTERN = r"^(ただし|なお|一方)"
    CONDITION_HEAD_PATTERN = r"^.+(場合|とき|時|際|なら)(、|は、|は)$"
    HEURISTIC_BOUNDARY_SPECS = (
        (
            "HX-001",
            "split_before_condition_clause",
            "split_after_condition_clause",
            r"、(?=[^、。]*(場合|とき|時|際|なら)(、|は、|は))",
            45,
            0.84,
            "end",
        ),
        (
            "HX-002",
            "split_as_exception",
            "split_as_exception",
            r"(?:^|、)(ただし.+?は(?:、)?)",
            35,
            0.88,
            "end",
        ),
        (
            "HX-003",
            "split_before_contextual_clause",
            "split_as_exception",
            r"、(?=(ただし|なお|一方))",
            45,
            0.82,
            "end",
        ),
        (
            "HX-004",
            "split_before_exclusion_clause",
            "split_as_exception",
            r"、(?=[^、。]*(を除いて|を除き|除き|除く)(、|。|$))",
            45,
            0.83,
            "end",
        ),
        (
            "HX-005",
            "split_as_exception",
            "split_as_exception",
            r"(?:^|、)([^、。]*(を除いて|を除き|除き)(?:、))",
            35,
            0.87,
            "end",
        ),
    )

    def __init__(
        self,
        *,
        clause_split_ruleset: ClauseSplitRuleSet | None = None,
        engine_policy_repository: EnginePolicyRepository | None = None,
    ) -> None:
        self.identity_service = FragmentIdentityService()
        repository = engine_policy_repository or EnginePolicyRepository()
        ruleset = clause_split_ruleset or repository.load_clause_split_ruleset()
        self.__class__ = self._build_configured_class(ruleset)

    @classmethod
    def _build_configured_class(cls, ruleset: ClauseSplitRuleSet) -> type["FragmentService"]:
        configured = cast(Any, type(f"{cls.__name__}Configured", (cls,), {}))
        configured.FRAGMENTABLE_BLOCK_TYPES = set(ruleset.fragmentable_block_types)
        configured.SUPPORTED_FRAGMENT_EFFECTS = set(ruleset.supported_fragment_effects)
        configured.CONDITION_TAIL_PATTERN = ruleset.condition_tail_pattern
        configured.STATE_TAIL_PATTERN = ruleset.state_tail_pattern
        configured.EXCEPTION_TAIL_PATTERN = ruleset.exception_tail_pattern
        configured.EXCLUSION_TAIL_PATTERN = ruleset.exclusion_tail_pattern
        configured.UNIT_START_PATTERN = ruleset.unit_start_pattern
        configured.CONDITION_HEAD_PATTERN = ruleset.condition_head_pattern
        configured.HEURISTIC_BOUNDARY_SPECS = tuple(
            (
                spec.rule_id,
                spec.effect,
                spec.suppression_effect,
                spec.pattern,
                spec.priority,
                spec.confidence,
                spec.boundary_mode,
            )
            for spec in ruleset.boundary_specs
        )
        return cast(type["FragmentService"], configured)

    @staticmethod
    def _resolve_document_block_rules(
        base_profile: BaseProfile,
        document_profile: BaseLayeredProfile | EffectiveProfile,
    ) -> list[FragmentRule]:
        """document_block 層向け rule を優先度順に解決する。"""
        active_rules = {
            rule.effect: rule
            for rule in base_profile.rules
            if rule.target_layer == "document_block"
        }
        for rule in document_profile.rules:
            if rule.target_layer != "document_block":
                continue
            if rule.action in {"add", "override"}:
                active_rules[rule.effect] = rule
            elif rule.action == "disable":
                active_rules.pop(rule.effect, None)
        return sorted(
            active_rules.values(),
            key=lambda rule: (rule.priority, -len(rule.pattern), rule.rule_id),
        )

    @staticmethod
    def _resolve_fragment_rules(
        base_profile: BaseProfile,
        document_profile: BaseLayeredProfile | EffectiveProfile,
    ) -> list[FragmentRule]:
        """raw_fragment 層向け rule を優先度順に解決する。"""
        active_rules = {
            rule.effect: rule
            for rule in base_profile.rules
            if rule.target_layer == "raw_fragment"
        }
        for rule in document_profile.rules:
            if rule.target_layer != "raw_fragment":
                continue
            if rule.action in {"add", "override"}:
                active_rules[rule.effect] = rule
            elif rule.action == "disable":
                active_rules.pop(rule.effect, None)
        return sorted(
            active_rules.values(),
            key=lambda rule: (rule.priority, -len(rule.pattern), rule.rule_id),
        )

    @staticmethod
    def _resolve_disabled_fragment_effects(
        document_profile: BaseLayeredProfile | EffectiveProfile,
    ) -> set[str]:
        return {
            rule.effect
            for rule in document_profile.rules
            if rule.target_layer == "raw_fragment" and rule.action == "disable"
        }

    @staticmethod
    def _find_boundaries_by_rule(text: str, rule: FragmentRule) -> list[int]:
        """rule.pattern の一致終端を split boundary 候補として返す。"""
        return [match.end() for match in re.finditer(rule.pattern, text)]

    @staticmethod
    def _append_decision(
        decisions_by_boundary: dict[int, FragmentSplitDecision],
        decision: FragmentSplitDecision,
    ) -> None:
        existing = decisions_by_boundary.get(decision.boundary)
        if existing is None or (decision.priority, -len(decision.pattern), decision.rule_id) < (
            existing.priority,
            -len(existing.pattern),
            existing.rule_id,
        ):
            decisions_by_boundary[decision.boundary] = decision

    @classmethod
    def _heuristic_split_decisions(cls, text: str) -> list[FragmentSplitDecision]:
        decisions: list[FragmentSplitDecision] = []
        for (
            rule_id,
            effect,
            _suppression_effect,
            pattern,
            priority,
            confidence,
            boundary_mode,
        ) in (
            cls.HEURISTIC_BOUNDARY_SPECS
        ):
            for match in re.finditer(pattern, text):
                boundary = match.end() if boundary_mode == "end" else match.start()
                if not 0 < boundary < len(text):
                    continue
                decisions.append(
                    FragmentSplitDecision(
                        rule_id=rule_id,
                        effect=effect,
                        pattern=pattern,
                        boundary=boundary,
                        priority=priority,
                        confidence=confidence,
                    )
                )
        return decisions

    def _find_clause_boundaries(
        self,
        text: str,
        rules: list[FragmentRule],
        disabled_effects: set[str] | None = None,
    ) -> list[FragmentSplitDecision]:
        """block text 内で分割位置と根拠を返す。"""
        decisions_by_boundary: dict[int, FragmentSplitDecision] = {}
        suppressed_effects = disabled_effects or set()

        for rule in rules:
            if rule.effect not in self.SUPPORTED_FRAGMENT_EFFECTS:
                continue
            for boundary in self._find_boundaries_by_rule(text, rule):
                if not 0 < boundary < len(text):
                    continue
                self._append_decision(
                    decisions_by_boundary,
                    FragmentSplitDecision(
                        rule_id=rule.rule_id,
                        effect=rule.effect,
                        pattern=rule.pattern,
                        boundary=boundary,
                        priority=rule.priority,
                        confidence=rule.confidence,
                    ),
                )

        for decision in self._heuristic_split_decisions(text):
            suppression_effect = next(
                (
                    heuristic_suppression_effect
                    for (
                        heuristic_rule_id,
                        _heuristic_effect,
                        heuristic_suppression_effect,
                        _pattern,
                        _priority,
                        _confidence,
                        _boundary_mode,
                    ) in self.HEURISTIC_BOUNDARY_SPECS
                    if heuristic_rule_id == decision.rule_id
                ),
                decision.effect,
            )
            if suppression_effect in suppressed_effects:
                continue
            self._append_decision(decisions_by_boundary, decision)

        return [decisions_by_boundary[boundary] for boundary in sorted(decisions_by_boundary)]

    @classmethod
    def _fragment_requires_completion(cls, text: str) -> bool:
        normalized = text.strip()
        if not normalized:
            return False
        return any(
            re.search(pattern, normalized) is not None
            for pattern in (
                cls.CONDITION_TAIL_PATTERN,
                cls.STATE_TAIL_PATTERN,
                cls.EXCEPTION_TAIL_PATTERN,
                cls.EXCLUSION_TAIL_PATTERN,
            )
        )

    @classmethod
    def _starts_new_analysis_unit(cls, text: str) -> bool:
        normalized = text.strip()
        if not normalized:
            return False
        if re.search(cls.UNIT_START_PATTERN, normalized):
            return True
        if re.search(cls.CONDITION_HEAD_PATTERN, normalized):
            return True
        return re.search(cls.EXCLUSION_TAIL_PATTERN, normalized) is not None

    def _group_raw_fragments_for_analysis(
        self,
        raw_group: list[RawFragment],
    ) -> list[list[RawFragment]]:
        grouped: list[list[RawFragment]] = []
        index = 0

        while index < len(raw_group):
            current_group = [raw_group[index]]
            index += 1

            while index < len(raw_group):
                current_text = "".join(fragment.text for fragment in current_group)
                next_text = raw_group[index].text
                starts_new_unit = self._starts_new_analysis_unit(next_text)
                requires_completion = self._fragment_requires_completion(current_text)
                if starts_new_unit and not requires_completion:
                    break
                if not requires_completion:
                    break
                current_group.append(raw_group[index])
                index += 1

            grouped.append(current_group)

        return grouped

    def _split_block_to_raw_parts(
        self,
        text: str,
        span_start: int,
        rules: list[FragmentRule],
        disabled_effects: set[str] | None = None,
    ) -> tuple[list[tuple[str, int, int]], list[FragmentSplitDecision]]:
        """sentence text を raw fragment 候補へ分割する。"""
        split_decisions = self._find_clause_boundaries(text, rules, disabled_effects)
        if not split_decisions:
            return (
                [(text, span_start, span_start + len(text))],
                [],
            )

        raw_parts: list[tuple[str, int, int]] = []
        part_start = 0
        for decision in split_decisions:
            raw_parts.append(
                (
                    text[part_start : decision.boundary],
                    span_start + part_start,
                    span_start + decision.boundary,
                )
            )
            part_start = decision.boundary

        raw_parts.append(
            (
                text[part_start:],
                span_start + part_start,
                span_start + len(text),
            )
        )
        return raw_parts, split_decisions

    @staticmethod
    def _split_block_to_sentences(
        block: DocumentBlock,
        document_block_rules: list[FragmentRule],
    ) -> list[tuple[str, int]]:
        """block text を sentence 単位に切り出す。"""
        sentences: list[tuple[str, int]] = []
        block_text = block.text
        base_start = block.span.start if block.span is not None else 0
        split_sentence_rule = next(
            (rule for rule in document_block_rules if rule.effect == "split_sentence"),
            None,
        )
        if split_sentence_rule is None:
            return [(block_text, base_start)]
        sentence_pattern = r"[^。]+。|[^。]+$"
        if split_sentence_rule is not None and re.search(r"[!?]", split_sentence_rule.pattern):
            sentence_pattern = r"[^。!?]+[。!?]|[^。!?]+$"
        for match in re.finditer(sentence_pattern, block_text):
            sentence_text = block_text[match.start() : match.end()].strip()
            if sentence_text:
                sentences.append((sentence_text, base_start + match.start()))
        return sentences or [(block_text, base_start)]

    def create_fragments(
        self,
        parse_result: DocumentParseResult,
        base_profile: BaseProfile,
        document_profile: BaseLayeredProfile | EffectiveProfile,
    ) -> tuple[list[RawFragment], list[AnalysisFragment]]:
        """DocumentParseResult を raw / analysis fragment に変換する。"""
        raw_fragments: list[RawFragment] = []
        analysis_fragments: list[AnalysisFragment] = []
        document_block_rules = self._resolve_document_block_rules(
            base_profile, document_profile
        )
        fragment_rules = self._resolve_fragment_rules(base_profile, document_profile)
        disabled_fragment_effects = self._resolve_disabled_fragment_effects(document_profile)
        raw_index = 1
        analysis_index = 1

        for block in parse_result.blocks:
            if block.block_type not in self.FRAGMENTABLE_BLOCK_TYPES:
                continue
            for sentence_index, (sentence_text, sentence_start) in enumerate(
                self._split_block_to_sentences(block, document_block_rules),
                start=1,
            ):
                raw_parts, split_decisions = self._split_block_to_raw_parts(
                    sentence_text,
                    sentence_start,
                    fragment_rules,
                    disabled_fragment_effects,
                )
                parent_fragment_id = (
                    f"BLK-{block.block_id}-{sentence_index:03d}"
                    if len(raw_parts) > 1
                    else None
                )
                group: list[RawFragment] = []

                for part_text, part_start, part_end in raw_parts:
                    raw_fragment = RawFragment(
                        fragment_id=f"F-{raw_index:04d}",
                        source_ref=parse_result.source_ref,
                        text=part_text,
                        sequence=raw_index,
                        span=Span(start=part_start, end=part_end),
                        document_profile_id=document_profile.profile_id,
                        base_profile_version=base_profile.version,
                        applied_rules=[rule.rule_id for rule in fragment_rules],
                        split_decisions=split_decisions,
                        source_block_id=block.block_id,
                        heading_path=block.heading_path,
                        parent_fragment_id=parent_fragment_id,
                        content_key=self.identity_service.build_content_key(part_text),
                        location_key=self.identity_service.build_location_key(
                            block.heading_path,
                            raw_index,
                        ),
                        source_fingerprint=self.identity_service.build_source_fingerprint(
                            part_text
                        ),
                    )
                    raw_fragment.fragment_key = self.identity_service.build_fragment_key(
                        raw_fragment.fragment_kind,
                        raw_fragment.content_key,
                    )
                    raw_fragments.append(raw_fragment)
                    group.append(raw_fragment)
                    raw_index += 1

                for analysis_group in self._group_raw_fragments_for_analysis(group):
                    analysis_text = "".join(fragment.text for fragment in analysis_group)
                    analysis_fragment = AnalysisFragment(
                        fragment_id=f"AF-{analysis_index:04d}",
                        source_ref=parse_result.source_ref,
                        text=analysis_text,
                        sequence=analysis_index,
                        raw_fragment_ids=[fragment.fragment_id for fragment in analysis_group],
                        source_block_ids=[block.block_id],
                        heading_path=block.heading_path,
                        context_window=ContextWindow(),
                        content_key=self.identity_service.build_content_key(analysis_text),
                        location_key=self.identity_service.build_location_key(
                            block.heading_path,
                            analysis_index,
                        ),
                        source_fingerprint=self.identity_service.build_source_fingerprint(
                            analysis_text
                        ),
                    )
                    analysis_fragment.fragment_key = self.identity_service.build_fragment_key(
                        analysis_fragment.fragment_kind,
                        analysis_fragment.content_key,
                    )
                    analysis_fragments.append(analysis_fragment)
                    analysis_index += 1

        for index, fragment in enumerate(analysis_fragments):
            prev_fragment_id = analysis_fragments[index - 1].fragment_id if index > 0 else None
            next_fragment_id = (
                analysis_fragments[index + 1].fragment_id
                if index + 1 < len(analysis_fragments)
                else None
            )
            fragment.context_window = ContextWindow(
                prev_fragment_id=prev_fragment_id,
                next_fragment_id=next_fragment_id,
            )

        return raw_fragments, analysis_fragments
