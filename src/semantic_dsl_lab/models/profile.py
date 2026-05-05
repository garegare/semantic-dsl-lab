from typing import Literal

from pydantic import BaseModel, Field

ProfileAction = Literal["add", "override", "disable"]
TargetLayer = Literal["document_block", "raw_fragment", "analysis_fragment"]
ProfileType = Literal["base", "domain", "document", "generated"]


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

    protected_phrases: "ProfileTermChanges" = Field(default_factory=lambda: ProfileTermChanges())
    protected_singleton_terms: "ProfileTermChanges" = Field(
        default_factory=lambda: ProfileTermChanges()
    )
    contextual_protected_terms: "ProfileTermChanges" = Field(
        default_factory=lambda: ProfileTermChanges()
    )
    context_terms: "ProfileTermChanges" = Field(default_factory=lambda: ProfileTermChanges())
    suppressed_terms: "ProfileTermChanges" = Field(default_factory=lambda: ProfileTermChanges())
    manual_terms: "ProfileTermChanges" = Field(default_factory=lambda: ProfileTermChanges())
    contextual_merge_blocklist: list[str] = Field(default_factory=list)


class ProfileTermChanges(BaseModel):
    """差分マージ用の add/remove 形式。"""

    add: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class EffectiveAICandidateReviewProfileSettings(BaseModel):
    """継承解決後の profile 補助設定。"""

    protected_phrases: list[str] = Field(default_factory=list)
    protected_singleton_terms: list[str] = Field(default_factory=list)
    contextual_protected_terms: list[str] = Field(default_factory=list)
    context_terms: list[str] = Field(default_factory=list)
    suppressed_terms: list[str] = Field(default_factory=list)
    manual_terms: list[str] = Field(default_factory=list)
    contextual_merge_blocklist: list[str] = Field(default_factory=list)


class BaseLayeredProfile(BaseModel):
    """継承可能な profile の共通定義。"""

    profile_id: str
    profile_type: ProfileType
    rules: list[FragmentRule] = Field(default_factory=list)
    ai_candidate_review: AICandidateReviewProfileSettings = Field(
        default_factory=AICandidateReviewProfileSettings
    )
    status: str = "draft"
    version: str = "v1"
    extends: str | None = None
    target_document: str | None = None


class BaseProfile(BaseLayeredProfile):
    """全文書共通の標準分割ルール。"""

    profile_type: Literal["base"] = "base"
    status: str = "approved"
    extends: None = None
    target_document: None = None


class DomainProfile(BaseLayeredProfile):
    """分野共通の追加・上書きルール。"""

    profile_type: Literal["domain"] = "domain"


class DocumentProfile(BaseLayeredProfile):
    """文書固有の追加・上書きルール。"""

    profile_type: Literal["document"] = "document"


class GeneratedProfile(BaseLayeredProfile):
    """AI/機械生成の document profile draft。"""

    profile_type: Literal["generated"] = "generated"
    status: str = "draft"


class EffectiveProfile(BaseModel):
    """継承解決後に runtime が参照する profile。"""

    profile_id: str
    profile_type: ProfileType
    rules: list[FragmentRule] = Field(default_factory=list)
    ai_candidate_review: EffectiveAICandidateReviewProfileSettings = Field(
        default_factory=EffectiveAICandidateReviewProfileSettings
    )
    status: str = "draft"
    version: str = "v1"
    extends: str | None = None
    target_document: str | None = None
    source_profile_ids: list[str] = Field(default_factory=list)


ResolvableProfile = DomainProfile | DocumentProfile | GeneratedProfile
ProfileModel = BaseProfile | DomainProfile | DocumentProfile | GeneratedProfile
