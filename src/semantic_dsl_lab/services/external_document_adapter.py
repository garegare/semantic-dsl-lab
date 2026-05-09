from semantic_dsl_lab.models.document_block import DocumentBlock, DocumentParseResult
from semantic_dsl_lab.models.external_document import (
    AdaptedDocument,
    AdaptedDocumentSummary,
    AdapterDiagnostic,
    ExternalDocumentPayload,
    ExternalDocumentSegment,
)
from semantic_dsl_lab.models.fragment import AnalysisFragment, ContextWindow, RawFragment, Span
from semantic_dsl_lab.services.fragment_identity_service import FragmentIdentityService


class ExternalDocumentAdapter:
    """外部 structured document JSON を canonical input へ変換する。"""

    FRAGMENTABLE_BLOCK_TYPES = {
        "paragraph",
        "list_item",
        "table_cell",
        "note",
        "unknown",
    }

    def __init__(self) -> None:
        self.identity_service = FragmentIdentityService()

    @staticmethod
    def _build_block_metadata(segment: ExternalDocumentSegment) -> dict[str, str]:
        metadata = dict(segment.metadata)
        location = segment.location
        for key, value in (
            ("page_index", location.page_index),
            ("sheet_name", location.sheet_name),
            ("sheet_range", location.sheet_range),
            ("table_index", location.table_index),
            ("row_index", location.row_index),
            ("column_index", location.column_index),
            ("paragraph_index", location.paragraph_index),
            ("cell_address", location.cell_address),
        ):
            if value is not None:
                metadata[key] = str(value)
        if location.section_path:
            metadata["section_path"] = " > ".join(location.section_path)
        metadata.update(location.metadata)
        metadata["adapter_source"] = "external_document_adapter"
        return metadata

    @staticmethod
    def _segment_heading_path(segment: ExternalDocumentSegment) -> list[str]:
        if segment.heading_path:
            return list(segment.heading_path)
        if segment.location.section_path:
            return list(segment.location.section_path)
        return []

    def _build_document_blocks(
        self,
        payload: ExternalDocumentPayload,
    ) -> tuple[list[DocumentBlock], list[AdapterDiagnostic], str]:
        blocks: list[DocumentBlock] = []
        diagnostics: list[AdapterDiagnostic] = []
        block_id_by_segment_id: dict[str, str] = {}
        source_lines: list[str] = []
        cursor = 0

        for sequence, segment in enumerate(payload.segments, start=1):
            block_id = f"B-{sequence:03d}"
            parent_block_id = (
                block_id_by_segment_id.get(segment.parent_segment_id)
                if segment.parent_segment_id is not None
                else None
            )
            if segment.parent_segment_id is not None and parent_block_id is None:
                diagnostics.append(
                    AdapterDiagnostic(
                        code="missing_parent_segment",
                        severity="warning",
                        message=(
                            f"parent segment '{segment.parent_segment_id}' was not found; "
                            "parent linkage was dropped"
                        ),
                        segment_id=segment.segment_id,
                    )
                )
            block_text = segment.text
            span = Span(start=cursor, end=cursor + len(block_text))
            source_lines.append(block_text)
            cursor = span.end + 1
            if not block_text.strip():
                diagnostics.append(
                    AdapterDiagnostic(
                        code="empty_segment_text",
                        severity="info",
                        message="segment text is empty; downstream fragment generation may skip it",
                        segment_id=segment.segment_id,
                    )
                )
            blocks.append(
                DocumentBlock(
                    block_id=block_id,
                    block_type=segment.segment_type,
                    text=block_text,
                    span=span,
                    source_ref=payload.source_ref,
                    sequence=sequence,
                    parent_block_id=parent_block_id,
                    depth=segment.depth,
                    heading_path=self._segment_heading_path(segment),
                    source_artifact_id=payload.payload_id,
                    source_element_ids=[segment.segment_id],
                    metadata=self._build_block_metadata(segment),
                )
            )
            block_id_by_segment_id[segment.segment_id] = block_id

        adapted_source_text = "\n".join(source_lines)
        if payload.source_text and payload.source_text != adapted_source_text:
            diagnostics.append(
                AdapterDiagnostic(
                    code="source_text_mismatch",
                    severity="warning",
                    message=(
                        "payload.source_text differed from adapter-composed text; "
                        "adapter-composed text was used for canonical spans"
                    ),
                )
            )
        return blocks, diagnostics, adapted_source_text

    def _build_fragments(
        self,
        parse_result: DocumentParseResult,
    ) -> tuple[list[RawFragment], list[AnalysisFragment]]:
        raw_fragments: list[RawFragment] = []
        analysis_fragments: list[AnalysisFragment] = []

        for block in parse_result.blocks:
            if block.block_type not in self.FRAGMENTABLE_BLOCK_TYPES:
                continue
            raw_fragment = RawFragment(
                fragment_id=f"F-{len(raw_fragments) + 1:04d}",
                source_ref=parse_result.source_ref,
                text=block.text,
                sequence=len(raw_fragments) + 1,
                span=block.span or Span(start=0, end=len(block.text)),
                document_profile_id="external_document_adapter",
                base_profile_version="external_document_adapter",
                applied_rules=[],
                split_decisions=[],
                source_block_id=block.block_id,
                heading_path=list(block.heading_path),
                parent_fragment_id=None,
                content_key=self.identity_service.build_content_key(block.text),
                location_key=self.identity_service.build_location_key(
                    block.heading_path,
                    len(raw_fragments) + 1,
                ),
                source_fingerprint=self.identity_service.build_source_fingerprint(block.text),
            )
            raw_fragment.fragment_key = self.identity_service.build_fragment_key(
                raw_fragment.fragment_kind,
                raw_fragment.content_key,
            )
            raw_fragments.append(raw_fragment)

            analysis_fragment = AnalysisFragment(
                fragment_id=f"AF-{len(analysis_fragments) + 1:04d}",
                source_ref=parse_result.source_ref,
                text=block.text,
                sequence=len(analysis_fragments) + 1,
                raw_fragment_ids=[raw_fragment.fragment_id],
                source_block_ids=[block.block_id],
                heading_path=list(block.heading_path),
                context_window=ContextWindow(),
                content_key=self.identity_service.build_content_key(block.text),
                location_key=self.identity_service.build_location_key(
                    block.heading_path,
                    len(analysis_fragments) + 1,
                ),
                source_fingerprint=self.identity_service.build_source_fingerprint(block.text),
            )
            analysis_fragment.fragment_key = self.identity_service.build_fragment_key(
                analysis_fragment.fragment_kind,
                analysis_fragment.content_key,
            )
            analysis_fragments.append(analysis_fragment)

        for index, fragment in enumerate(analysis_fragments):
            fragment.context_window = ContextWindow(
                prev_fragment_id=(
                    analysis_fragments[index - 1].fragment_id if index > 0 else None
                ),
                next_fragment_id=(
                    analysis_fragments[index + 1].fragment_id
                    if index + 1 < len(analysis_fragments)
                    else None
                ),
            )

        return raw_fragments, analysis_fragments

    def adapt(self, payload: ExternalDocumentPayload) -> AdaptedDocument:
        document_blocks, diagnostics, source_text = self._build_document_blocks(payload)
        parse_result = DocumentParseResult(
            source_ref=payload.source_ref,
            source_artifact_id=payload.payload_id,
            extracted_document_id=f"XD-{payload.payload_id}",
            blocks=document_blocks,
        )
        raw_fragments, analysis_fragments = self._build_fragments(parse_result)
        summary = AdaptedDocumentSummary(
            payload_id=payload.payload_id,
            source_ref=payload.source_ref,
            segment_count=len(payload.segments),
            document_block_count=len(document_blocks),
            raw_fragment_count=len(raw_fragments),
            analysis_fragment_count=len(analysis_fragments),
            diagnostic_count=len(diagnostics),
        )
        return AdaptedDocument(
            source_ref=payload.source_ref,
            source_text=source_text,
            document_parse_result=parse_result,
            raw_fragments=raw_fragments,
            analysis_fragments=analysis_fragments,
            diagnostics=diagnostics,
            summary=summary,
        )
