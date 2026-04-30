from typing import Protocol

from semantic_dsl_lab.models.document_block import (
    DocumentBlock,
    DocumentBlockType,
    DocumentParseResult,
)
from semantic_dsl_lab.models.extracted_document import ExtractedDocument
from semantic_dsl_lab.models.fragment import Span


class MarkdownTextParser(Protocol):
    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        """Parse text into canonical document blocks."""


class BaseDocumentParser:
    """共通 block 組み立てを持つ基底 parser。"""

    @staticmethod
    def _make_block(
        block_id: str,
        block_type: DocumentBlockType,
        text: str,
        source_ref: str,
        sequence: int,
        span: Span | None,
        parent_block_id: str | None,
        depth: int,
        heading_path: list[str],
        source_artifact_id: str | None = None,
        source_element_ids: list[str] | None = None,
        metadata: dict[str, str] | None = None,
    ) -> DocumentBlock:
        return DocumentBlock(
            block_id=block_id,
            block_type=block_type,
            text=text,
            source_ref=source_ref,
            sequence=sequence,
            span=span,
            parent_block_id=parent_block_id,
            depth=depth,
            heading_path=heading_path,
            source_artifact_id=source_artifact_id,
            source_element_ids=list(source_element_ids or []),
            metadata=metadata or {},
        )


class MarkdownExtractedDocumentCanonicalizer:
    """text 系 extracted document を既存 Markdown parser で canonical 化する。"""

    def __init__(self, parser: MarkdownTextParser | None = None) -> None:
        from semantic_dsl_lab.services.markdown_document_parser import MarkdownDocumentParser

        self.parser = parser or MarkdownDocumentParser()

    def canonicalize(self, extracted_document: ExtractedDocument) -> DocumentParseResult:
        raw_text_elements = [
            element for element in extracted_document.elements if element.element_type == "raw_text"
        ]
        source_text = "\n".join(element.text for element in raw_text_elements)
        parse_result = self.parser.parse(
            source_ref=extracted_document.source_ref,
            source_text=source_text,
        )
        source_element_ids = [element.element_id for element in raw_text_elements]
        for block in parse_result.blocks:
            block.source_artifact_id = extracted_document.artifact_id
            block.source_element_ids = list(source_element_ids)
        parse_result.source_artifact_id = extracted_document.artifact_id
        parse_result.extracted_document_id = extracted_document.extracted_document_id
        return parse_result


class StructuredExtractedDocumentCanonicalizer(BaseDocumentParser):
    """structured extracted document を canonical block へ変換する。"""

    CANONICAL_BLOCK_TYPES: dict[str, DocumentBlockType] = {
        "heading": "heading",
        "paragraph": "paragraph",
        "list_item": "list_item",
        "table": "table",
        "table_row": "table_row",
        "table_cell": "table_cell",
        "note": "note",
        "code_block": "code_block",
        "unknown": "unknown",
    }

    def canonicalize(self, extracted_document: ExtractedDocument) -> DocumentParseResult:
        blocks: list[DocumentBlock] = []
        block_ids_by_element_id: dict[str, str] = {}
        sequence = 1

        for element in extracted_document.elements:
            block_type = self.CANONICAL_BLOCK_TYPES.get(element.element_type)
            if block_type is None:
                continue
            block_id = f"B-{sequence:03d}"
            parent_block_id = (
                block_ids_by_element_id.get(element.parent_element_id)
                if element.parent_element_id is not None
                else None
            )
            metadata = dict(element.metadata)
            metadata["extraction_method"] = element.provenance.extraction_method
            blocks.append(
                self._make_block(
                    block_id=block_id,
                    block_type=block_type,
                    text=element.text,
                    source_ref=extracted_document.source_ref,
                    sequence=sequence,
                    span=element.provenance.span,
                    parent_block_id=parent_block_id,
                    depth=element.depth,
                    heading_path=list(element.heading_path),
                    source_artifact_id=extracted_document.artifact_id,
                    source_element_ids=[element.element_id],
                    metadata=metadata,
                )
            )
            block_ids_by_element_id[element.element_id] = block_id
            sequence += 1

        return DocumentParseResult(
            source_ref=extracted_document.source_ref,
            source_artifact_id=extracted_document.artifact_id,
            extracted_document_id=extracted_document.extracted_document_id,
            blocks=blocks,
        )
