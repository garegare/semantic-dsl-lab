from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.template import TemplateDefinition


class TemplateMatchService:
    """CandidateGraph の特徴から template を選ぶ service。"""

    @staticmethod
    def _has_signal(candidate_graph: CandidateGraph, name: str) -> bool:
        """前処理で立てた signal の有無を確認する。"""
        return any(signal.name == name and signal.value for signal in candidate_graph.signals)

    @staticmethod
    def _has_slot(candidate_graph: CandidateGraph, name: str, value: str | None = None) -> bool:
        """resolved slot の存在、または特定値への一致を確認する。"""
        return any(
            slot.name == name and (value is None or slot.value == value)
            for slot in candidate_graph.resolved_slots
        )

    def match(self, candidate_graph: CandidateGraph, templates: list[TemplateDefinition]) -> TemplateDefinition | None:
        """生テキストではなく CandidateGraph の特徴から template を選ぶ。"""
        priorities = [
            (
                "T003",
                self._has_signal(candidate_graph, "has_exception_clause")
                and self._has_signal(candidate_graph, "has_exclusion")
                and self._has_slot(candidate_graph, "exception_target"),
            ),
            (
                "T005",
                self._has_signal(candidate_graph, "has_locked_state")
                and self._has_signal(candidate_graph, "has_permission")
                and self._has_slot(candidate_graph, "actor", "C_ADMIN"),
            ),
            (
                "T004",
                self._has_signal(candidate_graph, "has_success_condition")
                and self._has_signal(candidate_graph, "has_update_action")
                and self._has_slot(candidate_graph, "attribute"),
            ),
            (
                "T001",
                self._has_signal(candidate_graph, "has_consecutive")
                and self._has_slot(candidate_graph, "count")
                and self._has_slot(candidate_graph, "event_action", "C_LOGIN")
                and self._has_slot(candidate_graph, "event_result", "RESULT_FAILURE")
                and self._has_slot(candidate_graph, "action", "C_LOCK"),
            ),
            ("T002", self._has_signal(candidate_graph, "has_permission")),
        ]
        # 優先度順に最初に成立した template を採用する。
        for template_id, matched in priorities:
            if matched:
                return next((template for template in templates if template.template_id == template_id), None)
        return None
