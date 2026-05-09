from typing import Literal

from pydantic import BaseModel, Field

AnalysisSessionStatus = Literal["active", "completed"]
AnalysisSourceKind = Literal["file"]
AnalysisDecisionStatus = Literal["approved", "edited", "rejected"]


class AnalysisSessionConfig(BaseModel):
    base_profile: str
    document_profile: str
    concepts: str
    results: str
    templates: str
    concept_seed: str | None = None


class AnalysisSessionRecord(BaseModel):
    session_id: str
    source_path: str
    source_kind: AnalysisSourceKind = "file"
    source_ref: str
    sessions_root: str
    session_dir: str
    artifacts_dir: str
    created_at: str
    updated_at: str
    status: AnalysisSessionStatus = "active"
    current_review_index: int = 0
    total_review_items: int = 0
    completed_review_items: int = 0
    config: AnalysisSessionConfig


class AnalysisReviewDecision(BaseModel):
    review_id: str
    candidate_id: str
    local_concept_id: str = ""
    decision_key: str = ""
    group_id: str | None = None
    status: AnalysisDecisionStatus
    action: str
    reviewer_note: str = ""
    updated_at: str


class AnalysisDecisionStore(BaseModel):
    decisions: list[AnalysisReviewDecision] = Field(default_factory=list)
