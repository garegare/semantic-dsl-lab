from typing import Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.document_block import DocumentParseResult
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment

ExternalDocumentSegmentType = Literal[
    "document",
    "heading",
    "paragraph",
    "list_item",
    "table",
    "table_row",
    "table_cell",
    "note",
    "code_block",
    "unknown",
]

AdapterDiagnosticSeverity = Literal["info", "warning", "error"]


class ExternalDocumentLocation(BaseModel):
    """外部 document JSON が持つ位置情報。"""

    page_index: int | None = None
    sheet_name: str | None = None
    sheet_range: str | None = None
    table_index: int | None = None
    row_index: int | None = None
    column_index: int | None = None
    paragraph_index: int | None = None
    cell_address: str | None = None
    section_path: list[str] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)


class ExternalDocumentSegment(BaseModel):
    """外部 pipeline が分解した document segment。"""

    segment_id: str
    segment_type: ExternalDocumentSegmentType
    text: str = ""
    parent_segment_id: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    depth: int = 0
    location: ExternalDocumentLocation = Field(default_factory=ExternalDocumentLocation)
    metadata: dict[str, str] = Field(default_factory=dict)


class ExternalDocumentPayload(BaseModel):
    """adapter 入力になる外部 document payload。"""

    payload_id: str
    source_ref: str
    source_type: str = "external_json"
    source_text: str = ""
    segments: list[ExternalDocumentSegment] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)


class AdapterDiagnostic(BaseModel):
    """adapter 実行時の診断。"""

    code: str
    severity: AdapterDiagnosticSeverity
    message: str
    segment_id: str | None = None


class AdaptedDocumentSummary(BaseModel):
    """adapter 出力の件数サマリ。"""

    payload_id: str
    source_ref: str
    segment_count: int = 0
    document_block_count: int = 0
    raw_fragment_count: int = 0
    analysis_fragment_count: int = 0
    diagnostic_count: int = 0


class AdaptedDocument(BaseModel):
    """外部 document payload を canonical input へ変換した結果。"""

    source_ref: str
    source_text: str
    document_parse_result: DocumentParseResult
    raw_fragments: list[RawFragment] = Field(default_factory=list)
    analysis_fragments: list[AnalysisFragment] = Field(default_factory=list)
    diagnostics: list[AdapterDiagnostic] = Field(default_factory=list)
    summary: AdaptedDocumentSummary
