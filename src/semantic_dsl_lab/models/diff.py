from typing import Literal

from pydantic import BaseModel, Field


class FragmentDiff(BaseModel):
    diff_id: str
    old_fragment_id: str | None = None
    new_fragment_id: str | None = None
    old_fragment_key: str | None = None
    new_fragment_key: str | None = None
    diff_type: Literal[
        "unchanged",
        "moved",
        "heading_changed",
        "text_changed",
        "added",
        "removed",
        "possibly_same",
    ]
    content_changed: bool
    location_changed: bool
    old_heading_path: list[str] = Field(default_factory=list)
    new_heading_path: list[str] = Field(default_factory=list)
    similarity: float | None = None
    evidence: list[str] = Field(default_factory=list)


class AstDiff(BaseModel):
    diff_id: str
    old_ast_id: str | None = None
    new_ast_id: str | None = None
    old_ast_key: str | None = None
    new_ast_key: str | None = None
    diff_type: Literal["unchanged", "modified", "added", "removed"]
    changed_slots: list[str] = Field(default_factory=list)
    impact_level: Literal["none", "low", "medium", "high"] = "none"
    source_fragment_diff_id: str | None = None
    evidence: list[str] = Field(default_factory=list)


class DocumentDiffResult(BaseModel):
    old_document_id: str
    new_document_id: str
    fragment_diffs: list[FragmentDiff] = Field(default_factory=list)
    ast_diffs: list[AstDiff] = Field(default_factory=list)
    summary: dict[str, int] = Field(default_factory=dict)
