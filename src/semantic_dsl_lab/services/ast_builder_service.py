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
from semantic_dsl_lab.models.template import TemplateBinding, TemplateMatchResult


class AstBuilderService:
    """template と resolved slot から AST を構築する service。"""

    @staticmethod
    def _get_binding(match_result: TemplateMatchResult, name: str) -> TemplateBinding | None:
        """template match 結果から binding を取り出す。"""
        for binding in match_result.bindings:
            if binding.name == name:
                return binding
        return None

    def build(self, fragment_id: str, match_result: TemplateMatchResult) -> tuple[AstNode | None, list[str]]:
        """template match 結果を使って AST を組み立てる。"""
        if not match_result.matched or match_result.template_id is None:
            return None, ["no_template_match"]

        if match_result.template_id == "T001":
            event_action = self._get_binding(match_result, "event_action")
            event_result = self._get_binding(match_result, "event_result")
            actor = self._get_binding(match_result, "actor")
            action = self._get_binding(match_result, "action")
            obj = self._get_binding(match_result, "object")
            count = self._get_binding(match_result, "count")
            unresolved = list(match_result.missing_bindings)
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
                            action=event_action.value,
                            result=event_result.value,
                        ),
                    ),
                    value=int(count.value),
                ),
                rule=ShallNode(
                    op="SHALL",
                    source_fragment_id=fragment_id,
                    actor=actor.value,
                    action=action.value,
                    object=obj.value,
                ),
            )
            return ast, unresolved

        if match_result.template_id == "T003":
            rule_ref = self._get_binding(match_result, "rule_ref")
            target_concept = self._get_binding(match_result, "exception_target")
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            ast = ExceptNode(
                op="EXCEPT",
                source_fragment_id=fragment_id,
                rule_ref=rule_ref.value,
                target=TargetNode(
                    op="TARGET",
                    source_fragment_id=fragment_id,
                    concept=target_concept.value,
                ),
            )
            return ast, unresolved

        if match_result.template_id == "T004":
            event_action = self._get_binding(match_result, "event_action")
            event_result = self._get_binding(match_result, "event_result")
            actor = self._get_binding(match_result, "actor")
            attribute = self._get_binding(match_result, "attribute")
            target = self._get_binding(match_result, "target")
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            ast = WhenNode(
                op="WHEN",
                source_fragment_id=fragment_id,
                condition=EventNode(
                    op="EVENT",
                    source_fragment_id=fragment_id,
                    action=event_action.value,
                    result=event_result.value,
                ),
                rule=UpdateNode(
                    op="UPDATE",
                    source_fragment_id=fragment_id,
                    actor=actor.value,
                    attribute=attribute.value,
                    target=target.value,
                ),
            )
            return ast, unresolved

        if match_result.template_id == "T005":
            entity = self._get_binding(match_result, "target")
            state = self._get_binding(match_result, "state")
            actor = self._get_binding(match_result, "actor")
            action = self._get_binding(match_result, "action")
            obj = self._get_binding(match_result, "object")
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            ast = WhenNode(
                op="WHEN",
                source_fragment_id=fragment_id,
                condition=StateNode(
                    op="STATE",
                    source_fragment_id=fragment_id,
                    entity=entity.value,
                    state=state.value,
                ),
                rule=MayNode(
                    op="MAY",
                    source_fragment_id=fragment_id,
                    actor=actor.value,
                    action=action.value,
                    object=obj.value,
                ),
            )
            return ast, unresolved

        if match_result.template_id == "T002":
            actor = self._get_binding(match_result, "actor")
            action = self._get_binding(match_result, "action")
            obj = self._get_binding(match_result, "object")
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            ast = MayNode(
                op="MAY",
                source_fragment_id=fragment_id,
                actor=actor.value,
                action=action.value,
                object=obj.value,
            )
            return ast, unresolved

        return None, ["unsupported_template"]
