import re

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
from semantic_dsl_lab.services.normalization_service import NormalizationService


class CandidateGraphService:
    """解析結果から CandidateGraph を構築する service。"""

    MODIFIER_SLOT_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
        ("medium", "C_CODE", ("コードで",)),
        ("via", "C_API", ("API経由で",)),
        ("using", "C_CODE", ("コードを使って",)),
        ("manner", "C_SAFELY", ("安全に",)),
        ("purpose", "C_AUDIT", ("監査のために",)),
        ("interface", "C_ADMIN_SCREEN", ("管理画面で",)),
    )

    def __init__(self) -> None:
        self.normalization_service = NormalizationService()

    SIGNAL_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("has_exception_clause", ("ただし",)),
        ("has_exclusion", ("対象外",)),
        ("has_consecutive", ("連続",)),
        ("has_permission", ("できる",)),
        ("has_success_condition", ("成功",)),
        ("has_failure_condition", ("失敗",)),
        ("has_update_action", ("更新",)),
        ("has_set_action", ("設定", "有効化", "付与")),
        ("has_clear_action", ("解除", "無効化", "クリア")),
        ("has_locked_state", ("ロックされた",)),
        ("has_prohibition", ("してはならない", "禁止", "できない", "しないでください")),
        ("has_recommendation", ("望ましい", "べき", "推奨")),
        (
            "has_obligation",
            (
                "しなければならない",
                "必要がある",
                "ものとする",
                "してください",
                "する必要があります",
            ),
        ),
    )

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

    @staticmethod
    def _find_block(
        blocks_by_id: dict[str, DocumentBlock],
        block_id: str | None,
    ) -> DocumentBlock | None:
        if block_id is None:
            return None
        return blocks_by_id.get(block_id)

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

        # signal は文の特徴を表す軽量なフラグで、template matching 側が参照する。
        for signal_name, patterns in self.SIGNAL_PATTERNS:
            if any(pattern in text for pattern in patterns):
                self._append_signal(signals, signal_name, "surface_rule")

        # resolved slot は AST 化で直接使う確定候補を入れる。
        for slot_name, slot_value, surfaces in self.MODIFIER_SLOT_RULES:
            matched_surface = next((surface for surface in surfaces if surface in text), None)
            if matched_surface is None:
                continue
            self._append_resolved_slot(
                resolved_slots,
                slot_name,
                slot_value,
                "surface_rule",
                source_text=matched_surface,
                evidence_refs=[f"surface_rule:{slot_name}={slot_value}:{matched_surface}"],
            )

        count_match = re.search(r"(\d+)回", text)
        if count_match:
            self._append_resolved_slot(
                resolved_slots,
                "count",
                count_match.group(1),
                "surface_rule",
                source_text=count_match.group(0),
                evidence_refs=[f"surface_rule:count={count_match.group(1)}"],
            )

        if "ログイン" in text:
            self._append_resolved_slot(
                resolved_slots,
                "event_action",
                "C_LOGIN",
                "dictionary",
                evidence_refs=["dictionary:ログイン->C_LOGIN"],
            )
        if "失敗" in text:
            self._append_resolved_slot(
                resolved_slots,
                "event_result",
                "RESULT_FAILURE",
                "result_dictionary",
                evidence_refs=["result_dictionary:失敗->RESULT_FAILURE"],
            )
        if "成功" in text:
            self._append_resolved_slot(
                resolved_slots,
                "event_result",
                "RESULT_SUCCESS",
                "result_dictionary",
                evidence_refs=["result_dictionary:成功->RESULT_SUCCESS"],
            )
        if "システム" in text:
            self._append_resolved_slot(
                resolved_slots,
                "actor",
                "C_SYSTEM",
                "dictionary",
                evidence_refs=["dictionary:システム->C_SYSTEM"],
            )
        if "管理者" in text:
            self._append_resolved_slot(
                resolved_slots,
                "actor",
                "C_ADMIN",
                "dictionary",
                evidence_refs=["dictionary:管理者->C_ADMIN"],
            )
        if "アカウント" in text:
            self._append_resolved_slot(
                resolved_slots,
                "object",
                "C_ACCOUNT",
                "dictionary",
                evidence_refs=["dictionary:アカウント->C_ACCOUNT"],
            )
            self._append_resolved_slot(
                resolved_slots,
                "target",
                "C_ACCOUNT",
                "dictionary",
                evidence_refs=["dictionary:アカウント->C_ACCOUNT"],
            )
        if "管理者アカウント" in text:
            self._append_resolved_slot(
                resolved_slots,
                "exception_target",
                "C_ADMIN_ACCOUNT",
                "dictionary",
                evidence_refs=["dictionary:管理者アカウント->C_ADMIN_ACCOUNT"],
            )
        if "ロック解除" in text:
            self._append_resolved_slot(
                resolved_slots,
                "action",
                "C_UNLOCK",
                "dictionary",
                evidence_refs=["dictionary:ロック解除->C_UNLOCK"],
            )
        elif "ロック" in text:
            self._append_resolved_slot(
                resolved_slots,
                "action",
                "C_LOCK",
                "dictionary",
                evidence_refs=["dictionary:ロック->C_LOCK"],
            )
        if "最終ログイン日時" in text:
            self._append_resolved_slot(
                resolved_slots,
                "attribute",
                "C_LAST_LOGIN_AT",
                "dictionary",
                evidence_refs=["dictionary:最終ログイン日時->C_LAST_LOGIN_AT"],
            )
        if "最終ログイン日時" in text and "ログイン" in text:
            self._append_resolved_slot(
                resolved_slots,
                "target",
                "C_ACCOUNT",
                "heuristic",
                evidence_refs=["heuristic:最終ログイン日時+ログイン->C_ACCOUNT"],
            )
        if "ロックされた" in text:
            self._append_resolved_slot(
                resolved_slots,
                "state",
                "LOCKED",
                "surface_rule",
                evidence_refs=["surface_rule:ロックされた->LOCKED"],
            )
        if self._has_signal(signals, "has_prohibition"):
            self._append_resolved_slot(
                resolved_slots,
                "rule_op",
                "MUST_NOT",
                "surface_rule",
                evidence_refs=["surface_rule:prohibition->MUST_NOT"],
            )
        elif self._has_signal(signals, "has_permission"):
            self._append_resolved_slot(
                resolved_slots,
                "rule_op",
                "MAY",
                "surface_rule",
                evidence_refs=["surface_rule:permission->MAY"],
            )
        elif self._has_signal(signals, "has_recommendation"):
            self._append_resolved_slot(
                resolved_slots,
                "rule_op",
                "SHOULD",
                "surface_rule",
                evidence_refs=["surface_rule:recommendation->SHOULD"],
            )
        elif self._has_signal(signals, "has_obligation"):
            self._append_resolved_slot(
                resolved_slots,
                "rule_op",
                "SHALL",
                "surface_rule",
                evidence_refs=["surface_rule:obligation->SHALL"],
            )

        if self._has_signal(signals, "has_clear_action"):
            self._append_resolved_slot(
                resolved_slots,
                "update_op",
                "CLEAR",
                "surface_rule",
                evidence_refs=["surface_rule:clear_action->CLEAR"],
            )
        elif self._has_signal(signals, "has_set_action"):
            self._append_resolved_slot(
                resolved_slots,
                "update_op",
                "SET",
                "surface_rule",
                evidence_refs=["surface_rule:set_action->SET"],
            )
        elif self._has_signal(signals, "has_update_action"):
            self._append_resolved_slot(
                resolved_slots,
                "update_op",
                "UPDATE",
                "surface_rule",
                evidence_refs=["surface_rule:update_action->UPDATE"],
            )

        self._infer_generic_slots(text, concepts, resolved_slots)

        source_block = (
            self._find_block(blocks_by_id, fragment.source_block_ids[0])
            if fragment.source_block_ids
            else None
        )
        if source_block is not None and source_block.block_type == "table_cell":
            row_block = self._find_block(blocks_by_id, source_block.parent_block_id)
            table_block = self._find_block(
                blocks_by_id,
                source_block.metadata.get("table_block_id"),
            )
            header_label = None
            if table_block is not None:
                header_row_id = f"{table_block.block_id}-R01"
                column_index = source_block.metadata.get("column_index")
                if column_index is not None:
                    header_cell = self._find_block(
                        blocks_by_id,
                        f"{header_row_id}-C{int(column_index):02d}",
                    )
                    header_label = header_cell.text if header_cell is not None else None
            if header_label:
                self._append_signal(signals, "has_table_header_context", "table_header")
                self._append_signal(signals, "has_table_condition", "table_header")
                self._append_resolved_slot(
                    resolved_slots,
                    "table_header",
                    header_label,
                    "table_header",
                    score=0.8,
                    evidence_refs=[f"table_header:{header_label}"],
                )
                self._append_resolved_slot(
                    resolved_slots,
                    "column_header",
                    header_label,
                    "table_header",
                    score=0.8,
                    evidence_refs=[f"table_header:{header_label}"],
                )
                nodes.append(
                    CandidateNode(
                        node_id=f"N-{node_index:03d}",
                        role="context",
                        surface=header_label,
                        evidences=[
                            CandidateEvidence(
                                source="table_header",
                                detail=header_label,
                                score=0.8,
                                source_block_id=source_block.block_id,
                                source_fragment_id=fragment.fragment_id,
                                heading_path=fragment.heading_path,
                                evidence_type="table_header_context",
                            )
                        ],
                    )
                )
                node_index += 1
            if row_block is not None:
                row_cells = [
                    block
                    for block in (document_blocks or [])
                    if block.parent_block_id == row_block.block_id
                    and block.block_type == "table_cell"
                ]
                row_cells = sorted(
                    row_cells,
                    key=lambda block: int(block.metadata.get("column_index", "0")),
                )
                row_context = " | ".join(
                    cell.text for cell in row_cells if cell.block_id != source_block.block_id
                ).strip()
                if row_context:
                    self._append_resolved_slot(
                        resolved_slots,
                        "table_row_context",
                        row_context,
                        "table_row",
                        score=0.55,
                        evidence_refs=[f"table_row_context:{row_context}"],
                    )
                self._append_resolved_slot(
                    resolved_slots,
                    "table_cell_context",
                    source_block.text,
                    "table_cell",
                    score=0.7,
                    evidence_refs=[f"table_cell_context:{source_block.text}"],
                )
                if row_cells and source_block.metadata.get("column_index") != "1":
                    row_header_cell = row_cells[0]
                    if row_header_cell.block_id != source_block.block_id and row_header_cell.text:
                        self._append_resolved_slot(
                            resolved_slots,
                            "row_header",
                            row_header_cell.text,
                            "table_row",
                            score=0.65,
                            evidence_refs=[f"row_header:{row_header_cell.text}"],
                        )
                self._append_resolved_slot(
                    resolved_slots,
                    "table_row_index",
                    row_block.metadata.get("row_index", "0"),
                    "table_row",
                    score=0.6,
                    evidence_refs=[
                        f"table_row:{row_block.metadata.get('row_index', '0')}"
                    ],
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
        unresolved = [] if nodes else ["no_dictionary_match"]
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
            unresolved=unresolved,
        )

    @staticmethod
    def _has_signal(signals: list[CandidateSignal], name: str) -> bool:
        return any(signal.name == name and signal.value for signal in signals)
