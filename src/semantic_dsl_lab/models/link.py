from typing import Literal

from pydantic import BaseModel, Field, model_validator

LinkStatus = Literal["confirmed", "candidate", "needs_review"]
LinkSource = Literal["ast", "fragment", "heuristic", "review"]
LinkFromType = Literal["rule"]
LinkToType = Literal[
    "rule",
    "analysis_fragment",
    "raw_fragment",
    "document_block",
    "concept",
    "result",
    "context",
    "table_header",
]


class Link(BaseModel):
    """Rule と concept / result の関連。"""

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
