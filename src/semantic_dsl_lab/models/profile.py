from typing import Literal

from pydantic import BaseModel, Field

ProfileAction = Literal["add", "override", "disable"]
TargetLayer = Literal["document_block", "raw_fragment", "analysis_fragment"]


class FragmentRule(BaseModel):
    """フラグメント分割や補正の個別ルール。"""

    rule_id: str
    action: ProfileAction
    pattern: str
    effect: str
    target_layer: TargetLayer = "raw_fragment"
    priority: int = 100
    confidence: float = 0.8


class ProfileImprovementCandidate(BaseModel):
    """profile 改善候補の集約結果。"""

    candidate_id: str
    kind: str
    effect: str | None = None
    summary: str
    source_fragment_ids: list[str] = Field(default_factory=list)
    source_issue: str = ""
    suggested_pattern: str | None = None
    evidence: list[str] = Field(default_factory=list)
    priority: int = 100


class AICandidateReviewProfileSettings(BaseModel):
    """AI candidate review 向けの profile 補助設定。"""

    contextual_merge_blocklist: list[str] = Field(default_factory=list)


class BaseProfile(BaseModel):
    """全文書共通の標準分割ルール。"""

    profile_id: str
    profile_type: Literal["base"] = "base"
    rules: list[FragmentRule] = Field(default_factory=list)
    status: str = "approved"
    version: str = "v1"


class DocumentProfile(BaseModel):
    """文書固有の追加・上書きルール。"""

    profile_id: str
    profile_type: Literal["document"] = "document"
    extends: str
    rules: list[FragmentRule] = Field(default_factory=list)
    ai_candidate_review: AICandidateReviewProfileSettings = Field(
        default_factory=AICandidateReviewProfileSettings
    )
    status: str = "draft"
