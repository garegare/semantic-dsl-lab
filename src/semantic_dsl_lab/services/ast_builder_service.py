from semantic_dsl_lab.models.ast import (
    AstNode,
    ConsecutiveNode,
    CountNode,
    EventNode,
    ExceptNode,
    MayNode,
    ShallNode,
    StateNode,
    TargetNode,
    UpdateNode,
    WhenNode,
)
from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.template import TemplateDefinition


class AstBuilderService:
    """template と resolved slot から AST を構築する service。"""

    @staticmethod
    def _get_slot(candidate_graph: CandidateGraph, name: str) -> str | None:
        """前処理で確定した slot 値を取り出す。"""
        for slot in candidate_graph.resolved_slots:
            if slot.name == name:
                return slot.value
        return None

    def build(self, candidate_graph: CandidateGraph, template: TemplateDefinition | None) -> tuple[AstNode | None, list[str]]:
        """template と resolved slot を使って AST を組み立てる。"""
        fragment_id = candidate_graph.fragment_id
        if template is None:
            return None, ["no_template_match"]

        if template.template_id == "T001":
            event_action = self._get_slot(candidate_graph, "event_action")
            event_result = self._get_slot(candidate_graph, "event_result")
            actor = self._get_slot(candidate_graph, "actor")
            action = self._get_slot(candidate_graph, "action")
            obj = self._get_slot(candidate_graph, "object")
            count_value = int(self._get_slot(candidate_graph, "count") or "1")
            # AST 化に必要な slot が欠けていれば unresolved として返す。
            unresolved = [
                name
                for name, value in (
                    ("event_action", event_action),
                    ("event_result", event_result),
                    ("actor", actor),
                    ("action", action),
                    ("object", obj),
                )
                if value is None
            ]
            if unresolved:
                return None, unresolved
            ast = WhenNode(
                op="WHEN",
                source_fragment_id=fragment_id,
                condition=CountNode(
                    op="COUNT",
                    source_fragment_id=fragment_id,
                    target=ConsecutiveNode(
                        op="CONSECUTIVE",
                        source_fragment_id=fragment_id,
                        target=EventNode(
                            op="EVENT",
                            source_fragment_id=fragment_id,
                            action=event_action,
                            result=event_result,
                        ),
                    ),
                    value=count_value,
                ),
                rule=ShallNode(
                    op="SHALL",
                    source_fragment_id=fragment_id,
                    actor=actor,
                    action=action,
                    object=obj,
                ),
            )
            return ast, unresolved

        if template.template_id == "T003":
            rule_ref = self._get_slot(candidate_graph, "rule_ref")
            target_concept = self._get_slot(candidate_graph, "exception_target")
            unresolved = [
                name for name, value in (("rule_ref", rule_ref), ("exception_target", target_concept)) if value is None
            ]
            if unresolved:
                return None, unresolved
            ast = ExceptNode(
                op="EXCEPT",
                source_fragment_id=fragment_id,
                rule_ref=rule_ref,
                target=TargetNode(
                    op="TARGET",
                    source_fragment_id=fragment_id,
                    concept=target_concept,
                ),
            )
            return ast, unresolved

        if template.template_id == "T004":
            event_action = self._get_slot(candidate_graph, "event_action")
            event_result = self._get_slot(candidate_graph, "event_result")
            actor = self._get_slot(candidate_graph, "actor")
            attribute = self._get_slot(candidate_graph, "attribute")
            target = self._get_slot(candidate_graph, "target")
            unresolved = [
                name
                for name, value in (
                    ("event_action", event_action),
                    ("event_result", event_result),
                    ("actor", actor),
                    ("attribute", attribute),
                    ("target", target),
                )
                if value is None
            ]
            if unresolved:
                return None, unresolved
            ast = WhenNode(
                op="WHEN",
                source_fragment_id=fragment_id,
                condition=EventNode(
                    op="EVENT",
                    source_fragment_id=fragment_id,
                    action=event_action,
                    result=event_result,
                ),
                rule=UpdateNode(
                    op="UPDATE",
                    source_fragment_id=fragment_id,
                    actor=actor,
                    attribute=attribute,
                    target=target,
                ),
            )
            return ast, unresolved

        if template.template_id == "T005":
            entity = self._get_slot(candidate_graph, "target")
            state = self._get_slot(candidate_graph, "state")
            actor = self._get_slot(candidate_graph, "actor")
            action = self._get_slot(candidate_graph, "action")
            obj = self._get_slot(candidate_graph, "object")
            unresolved = [
                name
                for name, value in (
                    ("target", entity),
                    ("state", state),
                    ("actor", actor),
                    ("action", action),
                    ("object", obj),
                )
                if value is None
            ]
            if unresolved:
                return None, unresolved
            ast = WhenNode(
                op="WHEN",
                source_fragment_id=fragment_id,
                condition=StateNode(
                    op="STATE",
                    source_fragment_id=fragment_id,
                    entity=entity,
                    state=state,
                ),
                rule=MayNode(
                    op="MAY",
                    source_fragment_id=fragment_id,
                    actor=actor,
                    action=action,
                    object=obj,
                ),
            )
            return ast, unresolved

        if template.template_id == "T002":
            actor = self._get_slot(candidate_graph, "actor")
            action = self._get_slot(candidate_graph, "action")
            obj = self._get_slot(candidate_graph, "object")
            unresolved = [
                name for name, value in (("actor", actor), ("action", action), ("object", obj)) if value is None
            ]
            if unresolved:
                return None, unresolved
            ast = MayNode(
                op="MAY",
                source_fragment_id=fragment_id,
                actor=actor,
                action=action,
                object=obj,
            )
            return ast, unresolved

        return None, ["unsupported_template"]
