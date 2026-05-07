import re

from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.template import (
    TemplateBinding,
    TemplateCandidateScore,
    TemplateConstraint,
    TemplateDefinition,
    TemplateMatchResult,
)


class TemplateMatchService:
    """CandidateGraph の特徴から template を選ぶ service。"""

    REASON_LABELS = {
        "has_exception_clause": "exception clause detected",
        "has_exclusion": "exclusion target resolved",
        "has_locked_state": "locked state detected",
        "has_permission": "permission expression detected",
        "has_success_condition": "success condition detected",
        "has_failure_condition": "failure condition detected",
        "has_consecutive": "consecutive condition detected",
        "has_prohibition": "prohibition expression detected",
        "has_recommendation": "recommendation expression detected",
        "has_table_condition": "table-derived condition detected",
        "count": "count slot available",
        "event_action": "event_action slot available",
        "event_result": "event_result slot available",
        "actor": "actor slot available",
        "action": "action slot available",
        "object": "object slot available",
        "attribute": "attribute slot available",
        "exception_target": "exception target slot available",
        "table_header": "table_header slot available",
        "target": "target slot available",
        "state": "state slot available",
        "event_result=RESULT_SUCCESS": "event_result=RESULT_SUCCESS resolved",
        "event_result=RESULT_FAILURE": "event_result=RESULT_FAILURE resolved",
        "rule_op=MAY": "rule_op=MAY resolved",
        "rule_op=MUST_NOT": "rule_op=MUST_NOT resolved",
        "rule_op=SHOULD": "rule_op=SHOULD resolved",
    }
    REQUIREMENT_LABELS = {
        "has_exception_clause": "ただし書きが検出できない",
        "has_exclusion": "除外表現が検出できない",
        "has_locked_state": "状態条件が検出できない",
        "has_permission": "許可表現が検出できない",
        "has_success_condition": "成功条件が検出できない",
        "has_failure_condition": "失敗条件が検出できない",
        "has_consecutive": "連続条件が検出できない",
        "has_prohibition": "禁止表現が検出できない",
        "has_recommendation": "推奨表現が検出できない",
        "has_table_condition": "表セル由来条件が検出できない",
        "exception_target": "例外対象の slot が取れていない",
        "table_header": "表ヘッダの slot が取れていない",
        "count": "回数 slot が取れていない",
        "attribute": "属性 slot が取れていない",
    }

    @staticmethod
    def _has_signal(candidate_graph: CandidateGraph, name: str) -> bool:
        return any(signal.name == name and signal.value for signal in candidate_graph.signals)

    @staticmethod
    def _has_slot(candidate_graph: CandidateGraph, name: str, value: str | None = None) -> bool:
        return any(
            slot.name == name and (value is None or slot.value == value)
            for slot in candidate_graph.resolved_slots
        )

    @staticmethod
    def _find_slot(candidate_graph: CandidateGraph, name: str) -> TemplateBinding | None:
        for slot in candidate_graph.resolved_slots:
            if slot.name == name:
                return TemplateBinding(
                    name=name,
                    value=slot.value,
                    source=slot.source,
                    source_text=slot.source_text,
                    score=slot.score,
                    evidence_refs=slot.evidence_refs,
                )
        return None

    def _describe_missing(self, requirement: str) -> str:
        return self.REQUIREMENT_LABELS.get(requirement, f"{requirement} が不足している")

    def _describe_reason(self, requirement: str) -> str:
        return self.REASON_LABELS.get(requirement, f"{requirement} resolved")

    def _evaluate_constraint(
        self,
        candidate_graph: CandidateGraph,
        constraint: TemplateConstraint,
    ) -> tuple[bool, str, str]:
        if constraint.key == "signal":
            matched = self._has_signal(candidate_graph, constraint.value)
            return matched, constraint.value, self._describe_reason(constraint.value)
        if constraint.key == "slot":
            matched = self._has_slot(candidate_graph, constraint.value)
            return matched, constraint.value, self._describe_reason(constraint.value)
        if constraint.key == "slot_equals":
            slot_name, _, expected_value = constraint.value.partition("=")
            matched = self._has_slot(candidate_graph, slot_name, expected_value)
            return matched, constraint.value, self._describe_reason(constraint.value)
        if constraint.key == "text_regex":
            matched = re.search(constraint.value, candidate_graph.text) is not None
            return matched, constraint.value, f"text_regex:{constraint.value}"
        return False, constraint.value, f"unsupported constraint: {constraint.key}"

    def _build_result(
        self,
        candidate_graph: CandidateGraph,
        template: TemplateDefinition,
        reasons: list[str],
        candidate_scores: list[TemplateCandidateScore],
    ) -> TemplateMatchResult:
        requested_bindings = list(
            dict.fromkeys([*template.required_bindings, *template.optional_bindings])
        )
        bindings = [
            binding
            for binding_name in requested_bindings
            if (binding := self._find_slot(candidate_graph, binding_name)) is not None
        ]
        missing_bindings = [
            binding_name
            for binding_name in template.required_bindings
            if not any(binding.name == binding_name for binding in bindings)
        ]
        score = 1.0 if not missing_bindings else max(0.0, 1.0 - 0.1 * len(missing_bindings))
        return TemplateMatchResult(
            template_id=template.template_id,
            matched=True,
            score=score,
            reasons=reasons,
            bindings=bindings,
            missing_bindings=missing_bindings,
            candidate_scores=candidate_scores,
        )

    def match(
        self,
        candidate_graph: CandidateGraph,
        templates: list[TemplateDefinition],
    ) -> TemplateMatchResult:
        """CandidateGraph に合う template を優先順に一つ選ぶ。"""
        candidate_scores: list[TemplateCandidateScore] = []
        for template in templates:
            evaluated = [
                self._evaluate_constraint(candidate_graph, constraint)
                for constraint in template.constraints
            ]
            missing_requirements = [
                self._describe_missing(requirement)
                for matched, requirement, _ in evaluated
                if not matched
            ]
            matched = not missing_requirements
            score = (
                1.0
                if not evaluated
                else len([1 for ok, _, _ in evaluated if ok]) / len(evaluated)
            )
            reasons = [reason for ok, _, reason in evaluated if ok]
            candidate_scores.append(
                TemplateCandidateScore(
                    template_id=template.template_id,
                    matched=matched,
                    score=score,
                    reasons=reasons,
                    missing_requirements=missing_requirements,
                )
            )
            if matched:
                return self._build_result(candidate_graph, template, reasons, candidate_scores)
        return TemplateMatchResult(
            reasons=["no template matched"],
            candidate_scores=candidate_scores,
        )
