from semantic_dsl_lab.models.candidate_graph import (
    CandidateEdge,
    CandidateEvidence,
    CandidateGraph,
    CandidateNode,
    CandidateSignal,
    CandidateSlot,
    ResolvedSlot,
)
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.document_block import DocumentBlock
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.parse import ParseResult
from semantic_dsl_lab.models.result_type import ResultType
from semantic_dsl_lab.services.candidate_graph_rule_hint_service import (
    CandidateGraphRuleHintService,
)
from semantic_dsl_lab.services.candidate_graph_table_context_service import (
    CandidateGraphTableContextService,
)
from semantic_dsl_lab.services.modifier_slot_service import ModifierSlotService
from semantic_dsl_lab.services.normalization_service import NormalizationService


class CandidateGraphService:
    """解析結果から CandidateGraph を構築する service。"""

    def __init__(self, normalization_service: NormalizationService | None = None) -> None:
        self.normalization_service = normalization_service or NormalizationService()
        self.modifier_slot_service = ModifierSlotService()
        self.rule_hint_service = CandidateGraphRuleHintService()
        self.table_context_service = CandidateGraphTableContextService()

    @staticmethod
    def _append_signal(signals: list[CandidateSignal], name: str, source: str) -> None:
        """同じ signal は重複登録しない。"""
        if any(signal.name == name for signal in signals):
            return
        signals.append(CandidateSignal(name=name, source=source))

    @staticmethod
    def _append_resolved_slot(
        resolved_slots: list[ResolvedSlot],
        name: str,
        value: str,
        source: str,
        source_text: str | None = None,
        score: float = 1.0,
        evidence_refs: list[str] | None = None,
    ) -> None:
        """後段で参照する確定候補を slot として保持する。"""
        if any(slot.name == name and slot.value == value for slot in resolved_slots):
            return
        resolved_slots.append(
            ResolvedSlot(
                name=name,
                value=value,
                source=source,
                source_text=source_text,
                score=score,
                evidence_refs=list(evidence_refs or []),
            )
        )

    def _infer_generic_slots(
        self,
        text: str,
        concepts: list[Concept],
        resolved_slots: list[ResolvedSlot],
    ) -> None:
        concept_type_by_id = {concept.concept_id: concept.type for concept in concepts}
        concept_values = [
            slot.value
            for slot in resolved_slots
            if slot.source == "dictionary" and slot.value.startswith("C_")
        ]
        action_candidates = [
            value for value in concept_values if concept_type_by_id.get(value) == "action"
        ]
        role_candidates = [
            value for value in concept_values if concept_type_by_id.get(value) == "role"
        ]
        entity_candidates = [
            value
            for value in concept_values
            if concept_type_by_id.get(value) in {"entity", "value", "state", "result"}
        ]
        attribute_candidates = [
            value for value in concept_values if concept_type_by_id.get(value) == "attribute"
        ]

        if action_candidates and not any(slot.name == "action" for slot in resolved_slots):
            self._append_resolved_slot(
                resolved_slots,
                "action",
                action_candidates[-1],
                "heuristic",
                score=0.55,
                evidence_refs=[f"heuristic:action={action_candidates[-1]}"],
            )
        if entity_candidates and not any(slot.name == "object" for slot in resolved_slots):
            self._append_resolved_slot(
                resolved_slots,
                "object",
                entity_candidates[0],
                "heuristic",
                score=0.5,
                evidence_refs=[f"heuristic:object={entity_candidates[0]}"],
            )
        if entity_candidates and not any(slot.name == "target" for slot in resolved_slots):
            self._append_resolved_slot(
                resolved_slots,
                "target",
                entity_candidates[0],
                "heuristic",
                score=0.45,
                evidence_refs=[f"heuristic:target={entity_candidates[0]}"],
            )
        if attribute_candidates and not any(slot.name == "attribute" for slot in resolved_slots):
            self._append_resolved_slot(
                resolved_slots,
                "attribute",
                attribute_candidates[0],
                "heuristic",
                score=0.5,
                evidence_refs=[f"heuristic:attribute={attribute_candidates[0]}"],
            )
        if role_candidates and not any(slot.name == "actor" for slot in resolved_slots):
            self._append_resolved_slot(
                resolved_slots,
                "actor",
                role_candidates[0],
                "heuristic",
                score=0.55,
                evidence_refs=[f"heuristic:actor={role_candidates[0]}"],
            )
        if (
            ("してください" in text or "しないでください" in text or "する必要があります" in text)
            and not any(slot.name == "actor" for slot in resolved_slots)
        ):
            self._append_resolved_slot(
                resolved_slots,
                "actor",
                "C_IMPLICIT_ACTOR",
                "heuristic",
                score=0.35,
                evidence_refs=["heuristic:implicit_actor"],
            )
        if (
            ("場合" in text or "とき" in text or "時" in text or "際" in text)
            and action_candidates
            and not any(slot.name == "event_action" for slot in resolved_slots)
        ):
            self._append_resolved_slot(
                resolved_slots,
                "event_action",
                action_candidates[0],
                "heuristic",
                score=0.4,
                evidence_refs=[f"heuristic:event_action={action_candidates[0]}"],
            )

    def build(
        self,
        fragment: AnalysisFragment,
        parsed: ParseResult,
        concepts: list[Concept],
        results: list[ResultType],
        document_blocks: list[DocumentBlock] | None = None,
        allowed_concept_ids: set[str] | None = None,
    ) -> CandidateGraph:
        """断片から template 判定用の中間表現を作る。"""
        text = fragment.text
        nodes: list[CandidateNode] = []
        signals: list[CandidateSignal] = []
        resolved_slots: list[ResolvedSlot] = []
        blocks_by_id = {block.block_id: block for block in (document_blocks or [])}
        concept_map = {
            alias: concept.concept_id
            for concept in concepts
            for alias in self.normalization_service.expand_aliases(
                [concept.canonical_name, *concept.aliases],
                "concept",
            )
        }
        result_map = {
            alias: result.result_id
            for result in results
            for alias in self.normalization_service.expand_aliases(
                [result.canonical_name, *result.aliases],
                "result",
            )
        }
        node_index = 1

        for surface, concept_id in concept_map.items():
            if surface in text:
                # 辞書一致した語を node として保持する。
                nodes.append(
                    CandidateNode(
                        node_id=f"N-{node_index:03d}",
                        role="concept",
                        surface=surface,
                        concept_id=concept_id,
                        evidences=[
                            CandidateEvidence(
                                source="dictionary",
                                detail=surface,
                                score=1.0,
                                source_block_id=fragment.source_block_ids[0]
                                if fragment.source_block_ids
                                else None,
                                source_fragment_id=fragment.fragment_id,
                                heading_path=fragment.heading_path,
                                evidence_type="fragment_text",
                            )
                        ],
                    )
                )
                self._append_resolved_slot(
                    resolved_slots,
                    concept_id.lower(),
                    concept_id,
                    "dictionary",
                    evidence_refs=[f"dictionary:{surface}->{concept_id}"],
                )
                bridged_result = self.normalization_service.bridge_action_to_result(surface)
                bridged_result_id = (
                    None if bridged_result is None else result_map.get(bridged_result)
                )
                if bridged_result_id is not None:
                    self._append_resolved_slot(
                        resolved_slots,
                        "event_result",
                        bridged_result_id,
                        "normalization_bridge",
                        score=0.75,
                        evidence_refs=[
                            f"normalization_bridge:action={surface}->result={bridged_result}"
                        ],
                    )
                node_index += 1

        for surface, result_id in result_map.items():
            if surface in text:
                # 結果語は event_result 候補としても使う。
                nodes.append(
                    CandidateNode(
                        node_id=f"N-{node_index:03d}",
                        role="result",
                        surface=surface,
                        result_id=result_id,
                        evidences=[
                            CandidateEvidence(
                                source="result_dictionary",
                                detail=surface,
                                score=1.0,
                                source_block_id=fragment.source_block_ids[0]
                                if fragment.source_block_ids
                                else None,
                                source_fragment_id=fragment.fragment_id,
                                heading_path=fragment.heading_path,
                                evidence_type="fragment_text",
                            )
                        ],
                    )
                )
                self._append_resolved_slot(
                    resolved_slots,
                    "event_result",
                    result_id,
                    "result_dictionary",
                    evidence_refs=[f"result_dictionary:{surface}->{result_id}"],
                )
                bridged_action = self.normalization_service.bridge_result_to_action(surface)
                bridged_concept_id = (
                    None if bridged_action is None else concept_map.get(bridged_action)
                )
                if bridged_concept_id is not None:
                    self._append_resolved_slot(
                        resolved_slots,
                        "action",
                        bridged_concept_id,
                        "normalization_bridge",
                        score=0.7,
                        evidence_refs=[
                            f"normalization_bridge:result={surface}->action={bridged_action}"
                        ],
                    )
                node_index += 1

        # resolved slot は AST 化で直接使う確定候補を入れる。
        modifier_slots, modifier_unresolved = self.modifier_slot_service.extract(
            text,
            concept_map,
            result_map,
            allowed_concept_ids=allowed_concept_ids,
        )
        for slot in modifier_slots:
            self._append_resolved_slot(
                resolved_slots,
                slot.name,
                slot.value,
                slot.source,
                source_text=slot.source_text,
                evidence_refs=slot.evidence_refs,
            )
        self.rule_hint_service.apply(text, signals, resolved_slots)

        self._infer_generic_slots(text, concepts, resolved_slots)
        node_index = self.table_context_service.apply(
            fragment,
            document_blocks,
            blocks_by_id,
            nodes,
            node_index,
            signals,
            resolved_slots,
        )

        if any("ログイン" in heading for heading in fragment.heading_path):
            nodes.append(
                CandidateNode(
                    node_id=f"N-{node_index:03d}",
                    role="context",
                    surface=" / ".join(fragment.heading_path),
                    concept_id="C_LOGIN",
                    evidences=[
                        CandidateEvidence(
                            source="heading_context",
                            detail=" / ".join(fragment.heading_path),
                            score=0.6,
                            source_block_id=fragment.source_block_ids[0]
                            if fragment.source_block_ids
                            else None,
                            source_fragment_id=fragment.fragment_id,
                            heading_path=fragment.heading_path,
                            evidence_type="heading_context",
                        )
                    ],
                )
            )
            node_index += 1

        # 主要語が一つも取れない場合だけ unresolved とする。
        unresolved = [*modifier_unresolved]
        if not nodes:
            unresolved.append("no_dictionary_match")
        return CandidateGraph(
            graph_id=f"CG-{fragment.fragment_id}",
            fragment_id=fragment.fragment_id,
            text=parsed.text,
            nodes=nodes,
            edges=[
                CandidateEdge(
                    from_node_id=nodes[0].node_id, to_node_id=nodes[-1].node_id, label="cooccurs"
                )
            ]
            if len(nodes) > 1
            else [],
            slots=[CandidateSlot(name="concepts", node_ids=[node.node_id for node in nodes])],
            resolved_slots=resolved_slots,
            signals=signals,
            unresolved=list(dict.fromkeys(unresolved)),
        )
