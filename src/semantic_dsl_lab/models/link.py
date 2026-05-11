from typing import Literal

from pydantic import BaseModel, Field, model_validator

LinkStatus = Literal["confirmed", "candidate", "needs_review", "rejected"]
LinkSource = Literal["ast", "fragment", "heuristic", "review"]
LinkFromType = Literal["rule", "spec_knowledge"]
LinkToType = Literal[
    "rule",
    "spec_knowledge",
    "analysis_fragment",
    "raw_fragment",
    "document_block",
    "concept",
    "result",
    "context",
    "table_header",
]


class Link(BaseModel):
    """Rule / spec knowledge と他の実体の関連。"""

    link_id: str
    from_type: LinkFromType
    from_id: str
    to_type: LinkToType
    to_id: str
    role: str
    confidence: float = 1.0
    status: LinkStatus = "confirmed"
    source: LinkSource = "ast"
    evidence: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_target_id(self) -> "Link":
        """concept / result link に自然語が混ざらないようにする。"""
        if self.to_type == "concept" and not self.to_id.startswith("C_"):
            raise ValueError("concept link must target a concept_id starting with 'C_'")
        if self.to_type == "result" and not self.to_id.startswith("RESULT_"):
            raise ValueError("result link must target a result_id starting with 'RESULT_'")
        return self


LinkReviewStatus = Literal["pending", "approved", "rejected", "edited"]
LinkReviewDecisionType = Literal["approve", "reject"]


class LinkReviewItem(BaseModel):
    """候補 link の人間確認単位。"""

    review_id: str
    link_id: str
    from_type: str
    from_id: str
    to_type: str
    to_id: str
    role: str
    confidence: float
    status: LinkStatus
    source: LinkSource
    evidence: list[str] = Field(default_factory=list)
    summary: str
    review_status: LinkReviewStatus = "pending"
    reviewer_note: str = ""


class LinkReviewDecision(BaseModel):
    """候補 link の採用 / 却下指示。"""

    link_id: str
    decision: LinkReviewDecisionType
    reviewer_note: str = ""
