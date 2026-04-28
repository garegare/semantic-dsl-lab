from typing import Literal

from pydantic import BaseModel, Field


class ConceptCandidate(BaseModel):
    """既存 concept 辞書へ追加検討する候補。"""

    candidate_id: str
    surface: str
    suggested_concept_id: str
    suggested_type: str
    aliases: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    source_block_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class ConceptSeedEntry(BaseModel):
    """bootstrap 用 concept 候補 seed。"""

    canonical: str
    variants: list[str] = Field(default_factory=list)
    concept_id: str
    concept_type: str


class ResultCandidate(BaseModel):
    """既存 result 辞書へ追加検討する候補。"""

    candidate_id: str
    surface: str
    suggested_result_id: str
    aliases: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    source_block_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class TemplateCandidate(BaseModel):
    """AST 化できなかった表現から起こす template 候補。"""

    candidate_id: str
    pattern_text: str
    suggested_template_id: str
    suggested_output_op: str
    required_slots: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class ProfileRuleCandidate(BaseModel):
    """document_profile へ追加検討する rule 候補。"""

    candidate_id: str
    pattern: str
    effect: str
    target_layer: str
    source_fragment_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class BootstrapReviewItem(BaseModel):
    """候補確認用の review item。"""

    review_id: str
    candidate_type: Literal["concept", "result", "template", "profile_rule"]
    candidate_id: str
    source_text: str
    suggestion: str
    evidence: list[str] = Field(default_factory=list)
    review_status: Literal["pending", "approved", "edited", "rejected"] = "pending"
    reviewer_note: str = ""


class ResourceBootstrapResult(BaseModel):
    """bootstrap pipeline の返却 DTO。"""

    concept_candidates: list[ConceptCandidate] = Field(default_factory=list)
    result_candidates: list[ResultCandidate] = Field(default_factory=list)
    template_candidates: list[TemplateCandidate] = Field(default_factory=list)
    profile_rule_candidates: list[ProfileRuleCandidate] = Field(default_factory=list)
    review_items: list[BootstrapReviewItem] = Field(default_factory=list)
