from typing import Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.validation_issue import ValidationIssue

FragmentDiffStatus = Literal[
    "unchanged",
    "moved",
    "heading_changed",
    "text_changed",
    "added",
    "removed",
]


class Span(BaseModel):
    """元文中の文字位置。"""

    start: int
    end: int


class FragmentSplitDecision(BaseModel):
    """fragment 分割時に採用した rule の記録。"""

    rule_id: str
    effect: str
    pattern: str
    boundary: int
    priority: int = 100
    confidence: float = 0.0


class FragmentValidationSuggestion(BaseModel):
    """fragment 改善候補の要約。"""

    kind: str
    message: str


class FragmentValidationReport(BaseModel):
    """analysis_fragment 単位の検証結果。"""

    analysis_fragment_id: str
    raw_fragment_ids: list[str] = Field(default_factory=list)
    sufficient_for_ast: bool = True
    needs_context: list[ValidationIssue] = Field(default_factory=list)
    blocking_issues: list[ValidationIssue] = Field(default_factory=list)
    warning_issues: list[ValidationIssue] = Field(default_factory=list)
    suggestions: list[FragmentValidationSuggestion] = Field(default_factory=list)


class Fragment(BaseModel):
    """raw / analysis の共通基底。"""

    fragment_id: str
    fragment_kind: Literal["raw_fragment", "analysis_fragment"]
    source_ref: str
    text: str
    status: str = "active"
    sequence: int = 0
    content_key: str = ""
    location_key: str = ""
    fragment_key: str = ""
    source_fingerprint: str = ""
    fragment_revision: int = 1
    lineage_id: str | None = None
    previous_fragment_id: str | None = None
    previous_fragment_revision: int | None = None
    previous_source_fingerprint: str | None = None
    diff_status: FragmentDiffStatus | None = None


class RawFragment(Fragment):
    """元文に忠実な最小分割単位。"""

    fragment_kind: Literal["raw_fragment"] = "raw_fragment"
    span: Span
    document_profile_id: str
    base_profile_version: str
    applied_rules: list[str] = Field(default_factory=list)
    split_decisions: list[FragmentSplitDecision] = Field(default_factory=list)
    source_block_id: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    parent_fragment_id: str | None = None


class ContextWindow(BaseModel):
    """analysis_fragment の前後関係。"""

    prev_fragment_id: str | None = None
    next_fragment_id: str | None = None


class AnalysisFragment(Fragment):
    """AST 生成に使う意味単位。"""

    fragment_kind: Literal["analysis_fragment"] = "analysis_fragment"
    raw_fragment_ids: list[str] = Field(default_factory=list)
    source_block_ids: list[str] = Field(default_factory=list)
    heading_path: list[str] = Field(default_factory=list)
    context_window: ContextWindow = Field(default_factory=ContextWindow)
