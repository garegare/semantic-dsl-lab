from typing import Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.fragment import Span

ExtractedElementType = Literal[
    "document",
    "heading",
    "paragraph",
    "list_item",
    "table",
    "table_row",
    "table_cell",
    "note",
    "code_block",
    "textbox",
    "image_text",
    "diagram_node",
    "diagram_edge",
    "raw_text",
    "unknown",
]


class SourceLocator(BaseModel):
    """抽出元を辿るための locator。"""

    page_index: int | None = None
    slide_index: int | None = None
    sheet_name: str | None = None
    sheet_range: str | None = None
    paragraph_index: int | None = None
    table_index: int | None = None
    row_index: int | None = None
    column_index: int | None = None
    shape_id: str | None = None


class ExtractionProvenance(BaseModel):
    """抽出方法と根拠。"""

    artifact_id: str
    source_locator: SourceLocator = Field(default_factory=SourceLocator)
    span: Span | None = None
    bbox: list[float] = Field(default_factory=list)
    extraction_method: str = "rule_based"
    confidence: float = 1.0
    evidence_refs: list[str] = Field(default_factory=list)


class ExtractedElement(BaseModel):
    """入力依存の抽出要素。"""

    element_id: str
    element_type: ExtractedElementType
    text: str = ""
    parent_element_id: str | None = None
    children_ids: list[str] = Field(default_factory=list)
    heading_path: list[str] = Field(default_factory=list)
    depth: int = 0
    metadata: dict[str, str] = Field(default_factory=dict)
    provenance: ExtractionProvenance


class ExtractedDocument(BaseModel):
    """入力依存の抽出結果。"""

    extracted_document_id: str
    source_ref: str
    artifact_id: str
    elements: list[ExtractedElement] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)
