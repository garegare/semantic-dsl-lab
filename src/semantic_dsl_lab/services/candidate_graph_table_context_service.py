from semantic_dsl_lab.models.candidate_graph import (
    CandidateEvidence,
    CandidateNode,
    CandidateSignal,
    ResolvedSlot,
)
from semantic_dsl_lab.models.document_block import DocumentBlock
from semantic_dsl_lab.models.fragment import AnalysisFragment


class CandidateGraphTableContextService:
    """表セル由来の局所 context を graph 用に補う service。"""

    @staticmethod
    def _append_signal(signals: list[CandidateSignal], name: str, source: str) -> None:
        if any(signal.name == name for signal in signals):
            return
        signals.append(CandidateSignal(name=name, source=source))

    @staticmethod
    def _append_slot(
        resolved_slots: list[ResolvedSlot],
        name: str,
        value: str,
        source: str,
        *,
        score: float,
        evidence_refs: list[str],
    ) -> None:
        if any(slot.name == name and slot.value == value for slot in resolved_slots):
            return
        resolved_slots.append(
            ResolvedSlot(
                name=name,
                value=value,
                source=source,
                score=score,
                evidence_refs=evidence_refs,
            )
        )

    @staticmethod
    def _find_block(
        blocks_by_id: dict[str, DocumentBlock],
        block_id: str | None,
    ) -> DocumentBlock | None:
        return None if block_id is None else blocks_by_id.get(block_id)

    def apply(
        self,
        fragment: AnalysisFragment,
        document_blocks: list[DocumentBlock] | None,
        blocks_by_id: dict[str, DocumentBlock],
        nodes: list[CandidateNode],
        node_index: int,
        signals: list[CandidateSignal],
        resolved_slots: list[ResolvedSlot],
    ) -> int:
        source_block = (
            self._find_block(blocks_by_id, fragment.source_block_ids[0])
            if fragment.source_block_ids
            else None
        )
        if source_block is None or source_block.block_type != "table_cell":
            return node_index

        row_block = self._find_block(blocks_by_id, source_block.parent_block_id)
        table_block = self._find_block(blocks_by_id, source_block.metadata.get("table_block_id"))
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
            for slot_name in ("table_header", "column_header"):
                self._append_slot(
                    resolved_slots,
                    slot_name,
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

        if row_block is None:
            return node_index
        row_cells = [
            block
            for block in (document_blocks or [])
            if block.parent_block_id == row_block.block_id and block.block_type == "table_cell"
        ]
        row_cells = sorted(
            row_cells,
            key=lambda block: int(block.metadata.get("column_index", "0")),
        )
        row_context = " | ".join(
            cell.text for cell in row_cells if cell.block_id != source_block.block_id
        ).strip()
        if row_context:
            self._append_slot(
                resolved_slots,
                "table_row_context",
                row_context,
                "table_row",
                score=0.55,
                evidence_refs=[f"table_row_context:{row_context}"],
            )
        self._append_slot(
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
                self._append_slot(
                    resolved_slots,
                    "row_header",
                    row_header_cell.text,
                    "table_row",
                    score=0.65,
                    evidence_refs=[f"row_header:{row_header_cell.text}"],
                )
        self._append_slot(
            resolved_slots,
            "table_row_index",
            row_block.metadata.get("row_index", "0"),
            "table_row",
            score=0.6,
            evidence_refs=[f"table_row:{row_block.metadata.get('row_index', '0')}"],
        )
        return node_index
