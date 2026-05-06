from semantic_dsl_lab.models.ast import (
    AstModifier,
    AstModifierKind,
    AstNode,
    AstNodeProvenance,
    ClearNode,
    ConsecutiveNode,
    CountNode,
    EventNode,
    ExceptNode,
    MayNode,
    MustNotNode,
    SetNode,
    ShallNode,
    ShouldNode,
    StateNode,
    TargetNode,
    UpdateNode,
    WhenNode,
)
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment
from semantic_dsl_lab.models.template import TemplateBinding, TemplateMatchResult
from semantic_dsl_lab.services.ast_metadata_service import AstMetadataService


class AstBuilderService:
    """template と resolved slot から AST を構築する service。"""

    MODIFIER_BINDING_NAMES: tuple[AstModifierKind, ...] = (
        "condition",
        "scope",
        "medium",
        "via",
        "using",
        "location",
        "interface",
        "timing",
        "purpose",
        "manner",
        "constraint",
        "frequency",
        "sequence",
    )

    @staticmethod
    def _get_binding(match_result: TemplateMatchResult, name: str) -> TemplateBinding | None:
        for binding in match_result.bindings:
            if binding.name == name:
                return binding
        return None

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
            source_fragment_key=fragment.fragment_key,
            source_fingerprint=fragment.source_fingerprint,
            source_block_id=fragment.source_block_ids[0] if fragment.source_block_ids else None,
            span=span,
            evidence_refs=list(dict.fromkeys(evidence_refs)),
        )

    def _binding_or_unresolved(
        self,
        match_result: TemplateMatchResult,
        names: list[str],
    ) -> tuple[dict[str, TemplateBinding], list[str]]:
        resolved: dict[str, TemplateBinding] = {}
        unresolved: list[str] = []
        for name in names:
            binding = self._get_binding(match_result, name)
            if binding is None:
                unresolved.append(f"missing_binding:{name}")
                continue
            resolved[name] = binding
        return resolved, unresolved

    def _merge_modifier_bindings(
        self,
        match_result: TemplateMatchResult,
        bindings: dict[str, TemplateBinding],
    ) -> dict[str, TemplateBinding]:
        merged = dict(bindings)
        for name in self.MODIFIER_BINDING_NAMES:
            binding = self._get_binding(match_result, name)
            if binding is not None:
                merged[name] = binding
        return merged

    def _build_event_condition(
        self,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        bindings: dict[str, TemplateBinding],
    ) -> EventNode:
        event_bindings = [
            bindings[name]
            for name in ("event_action", "event_result")
            if name in bindings
        ]
        event_provenance = self._build_provenance(fragment, raw_fragments, event_bindings)
        event_result = bindings["event_result"].value if "event_result" in bindings else None
        return EventNode(
            op="EVENT",
            provenance=event_provenance,
            action=bindings["event_action"].value,
            result=event_result,
        )

    def _build_modifiers(
        self,
        bindings: dict[str, TemplateBinding],
    ) -> list[AstModifier]:
        return [
            AstModifier(
                kind=name,
                value=bindings[name].value,
                source_text=bindings[name].source_text,
            )
            for name in self.MODIFIER_BINDING_NAMES
            if name in bindings
        ]

    def _build_condition(
        self,
        template_id: str,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        bindings: dict[str, TemplateBinding],
    ) -> AstNode:
        if template_id == "T005":
            state_bindings = [bindings["target"], bindings["state"]]
            return StateNode(
                op="STATE",
                provenance=self._build_provenance(fragment, raw_fragments, state_bindings),
                entity=bindings["target"].value,
                state=bindings["state"].value,
            )
        if template_id == "T001":
            event_node = self._build_event_condition(fragment, raw_fragments, bindings)
            count_binding = bindings["count"]
            return CountNode(
                op="COUNT",
                provenance=self._build_provenance(fragment, raw_fragments, [count_binding]),
                target=ConsecutiveNode(
                    op="CONSECUTIVE",
                    provenance=event_node.provenance,
                    target=event_node,
                ),
                value=int(count_binding.value),
            )
        if template_id in {"T004", "T006", "T008", "T009"}:
            return self._build_event_condition(fragment, raw_fragments, bindings)
        raise ValueError(f"unsupported condition template: {template_id}")

    def _build_rule_node(
        self,
        op: str,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        bindings: dict[str, TemplateBinding],
    ) -> AstNode:
        modifiers = self._build_modifiers(bindings)
        if op in {"SHALL", "MAY", "MUST_NOT", "SHOULD"}:
            rule_bindings = [
                bindings[name]
                for name in ("actor", "action", "object", *self.MODIFIER_BINDING_NAMES)
                if name in bindings
            ]
            provenance = self._build_provenance(fragment, raw_fragments, rule_bindings)
            if op == "SHALL":
                return ShallNode(
                    op="SHALL",
                    provenance=provenance,
                    actor=bindings["actor"].value,
                    action=bindings["action"].value,
                    object=bindings["object"].value,
                    modifiers=modifiers,
                )
            if op == "MAY":
                return MayNode(
                    op="MAY",
                    provenance=provenance,
                    actor=bindings["actor"].value,
                    action=bindings["action"].value,
                    object=bindings["object"].value,
                    modifiers=modifiers,
                )
            if op == "MUST_NOT":
                return MustNotNode(
                    op="MUST_NOT",
                    provenance=provenance,
                    actor=bindings["actor"].value,
                    action=bindings["action"].value,
                    object=bindings["object"].value,
                    modifiers=modifiers,
                )
            return ShouldNode(
                op="SHOULD",
                provenance=provenance,
                actor=bindings["actor"].value,
                action=bindings["action"].value,
                object=bindings["object"].value,
                modifiers=modifiers,
            )
        if op in {"UPDATE", "SET", "CLEAR"}:
            rule_bindings = [
                bindings[name]
                for name in ("actor", "attribute", "target", *self.MODIFIER_BINDING_NAMES)
                if name in bindings
            ]
            provenance = self._build_provenance(fragment, raw_fragments, rule_bindings)
            target = bindings["target"].value if "target" in bindings else None
            if op == "UPDATE":
                return UpdateNode(
                    op="UPDATE",
                    provenance=provenance,
                    actor=bindings["actor"].value,
                    attribute=bindings["attribute"].value,
                    target=target,
                    modifiers=modifiers,
                )
            if op == "SET":
                return SetNode(
                    op="SET",
                    provenance=provenance,
                    actor=bindings["actor"].value,
                    attribute=bindings["attribute"].value,
                    target=target,
                    modifiers=modifiers,
                )
            return ClearNode(
                op="CLEAR",
                provenance=provenance,
                actor=bindings["actor"].value,
                attribute=bindings["attribute"].value,
                target=target,
                modifiers=modifiers,
            )
        raise ValueError(f"unsupported rule op: {op}")

    def build(
        self,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        match_result: TemplateMatchResult,
    ) -> tuple[AstNode | None, list[str]]:
        """template match 結果を使って AST を組み立てる。"""
        if not match_result.matched or match_result.template_id is None:
            return None, ["no_template_match"]

        unresolved = [f"missing_binding:{name}" for name in match_result.missing_bindings]

        if match_result.template_id == "T003":
            bindings, missing = self._binding_or_unresolved(match_result, ["exception_target"])
            unresolved.extend(missing)
            if unresolved:
                return None, list(dict.fromkeys(unresolved))
            except_node = ExceptNode(
                op="EXCEPT",
                provenance=self._build_provenance(
                    fragment,
                    raw_fragments,
                    [bindings["exception_target"]],
                ),
                target=TargetNode(
                    op="TARGET",
                    provenance=self._build_provenance(
                        fragment,
                        raw_fragments,
                        [bindings["exception_target"]],
                    ),
                    concept=bindings["exception_target"].value,
                ),
            )
            return AstMetadataService.assign_metadata(except_node, fragment), []

        if match_result.template_id in {"T001", "T004", "T005", "T006", "T008", "T009"}:
            required = {
                "T001": ["event_action", "event_result", "actor", "action", "object", "count"],
                "T004": ["event_action", "event_result", "actor", "attribute", "target"],
                "T005": ["target", "state", "actor", "action", "object"],
                "T006": ["event_action", "event_result", "actor", "action", "object"],
                "T008": ["event_action", "event_result", "actor", "attribute", "target"],
                "T009": [
                    "table_header",
                    "event_action",
                    "event_result",
                    "actor",
                    "action",
                    "object",
                ],
            }[match_result.template_id]
            bindings, missing = self._binding_or_unresolved(match_result, required)
            unresolved.extend(missing)
            if "count" in bindings:
                try:
                    int(bindings["count"].value)
                except ValueError:
                    unresolved.append("invalid_count_value")
            if unresolved:
                return None, list(dict.fromkeys(unresolved))

            bindings = self._merge_modifier_bindings(match_result, bindings)
            rule_op = {
                "T001": "SHALL",
                "T004": "UPDATE",
                "T005": "MAY",
                "T006": "MUST_NOT",
                "T008": "UPDATE",
                "T009": "SHALL",
            }[match_result.template_id]
            condition = self._build_condition(
                match_result.template_id,
                fragment,
                raw_fragments,
                bindings,
            )
            rule_node = self._build_rule_node(rule_op, fragment, raw_fragments, bindings)
            when_bindings = list(bindings.values())
            when_node = WhenNode(
                op="WHEN",
                provenance=self._build_provenance(fragment, raw_fragments, when_bindings),
                condition=condition,
                rule=rule_node,
            )
            return AstMetadataService.assign_metadata(when_node, fragment), []

        if match_result.template_id in {"T002", "T007"}:
            rule_op = {"T002": "MAY", "T007": "SHOULD"}[match_result.template_id]
            bindings, missing = self._binding_or_unresolved(
                match_result,
                ["actor", "action", "object"],
            )
            unresolved.extend(missing)
            if unresolved:
                return None, list(dict.fromkeys(unresolved))
            bindings = self._merge_modifier_bindings(match_result, bindings)
            rule_node = self._build_rule_node(rule_op, fragment, raw_fragments, bindings)
            return AstMetadataService.assign_metadata(rule_node, fragment), []

        if match_result.template_id is not None and match_result.template_id.startswith(
            "T_DRAFT_"
        ):
            if "_WHEN_" in match_result.template_id:
                bindings, missing = self._binding_or_unresolved(
                    match_result,
                    ["event_action", "event_result", "actor", "action", "object"],
                )
                unresolved.extend(missing)
                if unresolved:
                    return None, list(dict.fromkeys(unresolved))
                condition = self._build_event_condition(fragment, raw_fragments, bindings)
                bindings = self._merge_modifier_bindings(match_result, bindings)
                rule_op_binding = self._get_binding(match_result, "rule_op")
                rule_op = (
                    "MUST_NOT"
                    if rule_op_binding is not None and rule_op_binding.value == "MUST_NOT"
                    else "SHALL"
                )
                when_node = WhenNode(
                    op="WHEN",
                    provenance=self._build_provenance(
                        fragment,
                        raw_fragments,
                        list(bindings.values()),
                    ),
                    condition=condition,
                    rule=self._build_rule_node(rule_op, fragment, raw_fragments, bindings),
                )
                return AstMetadataService.assign_metadata(when_node, fragment), []
            if any(
                marker in match_result.template_id
                for marker in ("_SHALL_", "_MUST_NOT_", "_SHOULD_", "_MAY_")
            ):
                bindings, missing = self._binding_or_unresolved(
                    match_result,
                    ["actor", "action", "object"],
                )
                unresolved.extend(missing)
                if unresolved:
                    return None, list(dict.fromkeys(unresolved))
                bindings = self._merge_modifier_bindings(match_result, bindings)
                for marker, rule_op in (
                    ("_SHALL_", "SHALL"),
                    ("_MUST_NOT_", "MUST_NOT"),
                    ("_SHOULD_", "SHOULD"),
                    ("_MAY_", "MAY"),
                ):
                    if marker in match_result.template_id:
                        rule_node = self._build_rule_node(
                            rule_op, fragment, raw_fragments, bindings
                        )
                        return AstMetadataService.assign_metadata(rule_node, fragment), []

        return None, ["unsupported_template"]
