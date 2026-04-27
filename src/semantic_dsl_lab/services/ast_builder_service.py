from semantic_dsl_lab.models.ast import (
    AstNode,
    AstNodeProvenance,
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
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment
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

    @staticmethod
    def _require_binding(match_result: TemplateMatchResult, name: str) -> TemplateBinding:
        """必須 binding を取り出し、欠けていれば失敗させる。"""
        binding = AstBuilderService._get_binding(match_result, name)
        if binding is None:
            raise ValueError(f"missing binding: {name}")
        return binding

    @staticmethod
    def _build_provenance(
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        bindings: list[TemplateBinding] | None = None,
    ) -> AstNodeProvenance:
        span = None
        if raw_fragments:
            span = raw_fragments[0].span.model_copy(
                update={
                    "start": min(raw_fragment.span.start for raw_fragment in raw_fragments),
                    "end": max(raw_fragment.span.end for raw_fragment in raw_fragments),
                }
            )
        evidence_refs = [
            evidence_ref
            for binding in (bindings or [])
            for evidence_ref in binding.evidence_refs
        ]
        return AstNodeProvenance(
            source_fragment_id=fragment.fragment_id,
            source_block_id=fragment.source_block_ids[0] if fragment.source_block_ids else None,
            span=span,
            evidence_refs=list(dict.fromkeys(evidence_refs)),
        )

    def build(
        self,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        match_result: TemplateMatchResult,
    ) -> tuple[AstNode | None, list[str]]:
        """template match 結果を使って AST を組み立てる。"""
        if not match_result.matched or match_result.template_id is None:
            return None, ["no_template_match"]

        if match_result.template_id == "T001":
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            event_action = self._require_binding(match_result, "event_action")
            event_result = self._require_binding(match_result, "event_result")
            actor = self._require_binding(match_result, "actor")
            action = self._require_binding(match_result, "action")
            obj = self._require_binding(match_result, "object")
            count = self._require_binding(match_result, "count")
            event_provenance = self._build_provenance(
                fragment, raw_fragments, [event_action, event_result]
            )
            rule_provenance = self._build_provenance(fragment, raw_fragments, [actor, action, obj])
            return (
                WhenNode(
                    op="WHEN",
                    provenance=self._build_provenance(
                        fragment,
                        raw_fragments,
                        [event_action, event_result, actor, action, obj, count],
                    ),
                    condition=CountNode(
                        op="COUNT",
                        provenance=self._build_provenance(fragment, raw_fragments, [count]),
                        target=ConsecutiveNode(
                            op="CONSECUTIVE",
                            provenance=event_provenance,
                            target=EventNode(
                                op="EVENT",
                                provenance=event_provenance,
                                action=event_action.value,
                                result=event_result.value,
                            ),
                        ),
                        value=int(count.value),
                    ),
                    rule=ShallNode(
                        op="SHALL",
                        provenance=rule_provenance,
                        actor=actor.value,
                        action=action.value,
                        object=obj.value,
                    ),
                ),
                unresolved,
            )

        if match_result.template_id == "T003":
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            target_concept = self._require_binding(match_result, "exception_target")
            return (
                ExceptNode(
                    op="EXCEPT",
                    provenance=self._build_provenance(
                        fragment,
                        raw_fragments,
                        [target_concept],
                    ),
                    target=TargetNode(
                        op="TARGET",
                        provenance=self._build_provenance(
                            fragment,
                            raw_fragments,
                            [target_concept],
                        ),
                        concept=target_concept.value,
                    ),
                ),
                unresolved,
            )

        if match_result.template_id == "T004":
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            event_action = self._require_binding(match_result, "event_action")
            event_result = self._require_binding(match_result, "event_result")
            actor = self._require_binding(match_result, "actor")
            attribute = self._require_binding(match_result, "attribute")
            target = self._require_binding(match_result, "target")
            event_provenance = self._build_provenance(
                fragment, raw_fragments, [event_action, event_result]
            )
            return (
                WhenNode(
                    op="WHEN",
                    provenance=self._build_provenance(
                        fragment,
                        raw_fragments,
                        [event_action, event_result, actor, attribute, target],
                    ),
                    condition=EventNode(
                        op="EVENT",
                        provenance=event_provenance,
                        action=event_action.value,
                        result=event_result.value,
                    ),
                    rule=UpdateNode(
                        op="UPDATE",
                        provenance=self._build_provenance(
                            fragment, raw_fragments, [actor, attribute, target]
                        ),
                        actor=actor.value,
                        attribute=attribute.value,
                        target=target.value,
                    ),
                ),
                unresolved,
            )

        if match_result.template_id == "T005":
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            entity = self._require_binding(match_result, "target")
            state = self._require_binding(match_result, "state")
            actor = self._require_binding(match_result, "actor")
            action = self._require_binding(match_result, "action")
            obj = self._require_binding(match_result, "object")
            state_provenance = self._build_provenance(fragment, raw_fragments, [entity, state])
            return (
                WhenNode(
                    op="WHEN",
                    provenance=self._build_provenance(
                        fragment,
                        raw_fragments,
                        [entity, state, actor, action, obj],
                    ),
                    condition=StateNode(
                        op="STATE",
                        provenance=state_provenance,
                        entity=entity.value,
                        state=state.value,
                    ),
                    rule=MayNode(
                        op="MAY",
                        provenance=self._build_provenance(
                            fragment,
                            raw_fragments,
                            [actor, action, obj],
                        ),
                        actor=actor.value,
                        action=action.value,
                        object=obj.value,
                    ),
                ),
                unresolved,
            )

        if match_result.template_id == "T002":
            unresolved = list(match_result.missing_bindings)
            if unresolved:
                return None, unresolved
            actor = self._require_binding(match_result, "actor")
            action = self._require_binding(match_result, "action")
            obj = self._require_binding(match_result, "object")
            return (
                MayNode(
                    op="MAY",
                    provenance=self._build_provenance(
                        fragment,
                        raw_fragments,
                        [actor, action, obj],
                    ),
                    actor=actor.value,
                    action=action.value,
                    object=obj.value,
                ),
                unresolved,
            )

        return None, ["unsupported_template"]
