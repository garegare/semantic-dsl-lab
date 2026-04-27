from typing import Literal

from pydantic import BaseModel, Field

LinkStatus = Literal["confirmed", "candidate", "needs_review"]
LinkSource = Literal["ast", "fragment", "heuristic", "review"]


class Link(BaseModel):
    """Rule と concept / result の関連。"""

    link_id: str
    from_type: str
    from_id: str
    to_type: str
    to_id: str
    role: str
    confidence: float = 1.0
    status: LinkStatus = "confirmed"
    source: LinkSource = "ast"
    evidence: list[str] = Field(default_factory=list)
