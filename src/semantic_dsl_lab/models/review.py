from typing import Literal

from pydantic import BaseModel, Field

ReviewStatus = Literal["pending", "approved", "edited", "rejected"]
ReviewTemplateCandidateStatus = Literal["selected", "matched", "rejected"]
QueueType = Literal["fallback", "review"]
QueueStatus = Literal["pending", "ready", "needs_attention"]
ReviewNoteSignalKind = Literal[
    "clarify_scope",
    "add_table_rule",
    "add_context_rule",
    "review_split_rule",
    "review_feedback",
]


class ReviewNoteSignal(BaseModel):
    """reviewer note から抽出した構造化シグナル。"""

    kind: ReviewNoteSignalKind = "review_feedback"
    effect: str | None = None
    summary: str = ""
    evidence: str = ""
    suggested_pattern: str | None = None


class ReviewTemplateCandidateSummary(BaseModel):
    """review 画面で template 候補を表示する要約。"""

    template_id: str
    status: ReviewTemplateCandidateStatus = "rejected"
    matched: bool = False
    score: float = 0.0
    summary: str = ""
    reasons: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)


class ReviewTemplateMatchSummary(BaseModel):
    """review 画面で確認する template 適用結果の要約。"""

    selected_template_id: str | None = None
    selected_summary: str = ""
    selected_reasons: list[str] = Field(default_factory=list)
    binding_summaries: list[str] = Field(default_factory=list)
    missing_binding_summaries: list[str] = Field(default_factory=list)
    candidates: list[ReviewTemplateCandidateSummary] = Field(default_factory=list)


class ReviewItem(BaseModel):
    """人間確認画面で扱う review 単位。"""

    review_id: str
    rule_id: str
    analysis_fragment_id: str | None = None
    source_text: str
    block_type: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    raw_fragments: list[str] = Field(default_factory=list)
    analysis_fragment_text: str = ""
    generated_text: str
    confidence: float
    unresolved: list[str] = Field(default_factory=list)
    fragment_validation_summary: list[str] = Field(default_factory=list)
    trace_summary: list[str] = Field(default_factory=list)
    link_summary: list[str] = Field(default_factory=list)
    related_link_review_ids: list[str] = Field(default_factory=list)
    template_match_summary: ReviewTemplateMatchSummary = Field(
        default_factory=ReviewTemplateMatchSummary
    )
    review_status: ReviewStatus = "pending"
    reviewer_note: str = ""
    reviewer_note_signals: list[ReviewNoteSignal] = Field(default_factory=list)


class QueueItem(BaseModel):
    """review / fallback 導線に載せる待ち行列項目。"""

    queue_id: str
    queue_type: QueueType
    analysis_fragment_id: str
    block_type: str | None = None
    source_text: str
    reasons: list[str] = Field(default_factory=list)
    review_id: str | None = None
    status: QueueStatus = "pending"
