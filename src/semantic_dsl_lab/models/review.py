from typing import Literal

from pydantic import BaseModel, Field


ReviewStatus = Literal["pending", "approved", "edited", "rejected"]


class ReviewItem(BaseModel):
    """人間確認画面で扱う review 単位。"""
    review_id: str
    rule_id: str
    source_text: str
    generated_text: str
    confidence: float
    unresolved: list[str] = Field(default_factory=list)
    review_status: ReviewStatus = "pending"
    reviewer_note: str = ""
