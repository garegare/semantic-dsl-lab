from pydantic import BaseModel, Field


class ConfidenceBreakdown(BaseModel):
    """confidence の内訳。"""

    split_confidence: float = 0.0
    parse_confidence: float = 0.0
    concept_confidence: float = 0.0
    template_confidence: float = 0.0


class ConceptMatch(BaseModel):
    """surface と concept / result の対応候補。"""

    surface: str
    concept_id: str | None = None
    result_id: str | None = None
    score: float = 0.0


class ParseTrace(BaseModel):
    """抽出過程を後から追えるように残す監査データ。"""

    trace_id: str
    rule_id: str
    fragment_ids: list[str] = Field(default_factory=list)
    block_ids: list[str] = Field(default_factory=list)
    template_id: str | None = None
    concept_matches: list[ConceptMatch] = Field(default_factory=list)
    profile_rules: list[str] = Field(default_factory=list)
    decision_log: list[str] = Field(default_factory=list)
    link_summary: list[str] = Field(default_factory=list)
    link_review_summary: list[str] = Field(default_factory=list)
    confidence_breakdown: ConfidenceBreakdown = Field(default_factory=ConfidenceBreakdown)
