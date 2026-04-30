from typing import Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.fragment import Span
from semantic_dsl_lab.models.validation_issue import ValidationIssue

DocumentBlockType = Literal[
    "document",
    "section",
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


class DocumentBlock(BaseModel):
    """入力文書を正規化した構造 block。"""

    block_id: str
    block_type: DocumentBlockType
    text: str
    span: Span | None = None
    source_ref: str
    sequence: int
    parent_block_id: str | None = None
    depth: int = 0
    heading_path: list[str] = Field(default_factory=list)
    source_artifact_id: str | None = None
    source_element_ids: list[str] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)


class DocumentParseResult(BaseModel):
    """文書パース結果の block 一覧。"""

    source_ref: str
    source_artifact_id: str | None = None
    extracted_document_id: str | None = None
    blocks: list[DocumentBlock] = Field(default_factory=list)


class DocumentBlockExpectation(BaseModel):
    """validation で比較する block 期待値。"""

    block_type: DocumentBlockType
    text: str
    depth: int = 0
    heading_path: list[str] = Field(default_factory=list)


class DocumentBlockValidationReport(BaseModel):
    """block 単位の文書構造検証結果。"""

    block_id: str
    block_type: DocumentBlockType
    heading_path: list[str] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)
    warning_issues: list[ValidationIssue] = Field(default_factory=list)
