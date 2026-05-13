from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ProfileTermType = Literal[
    "protected_phrases",
    "protected_singleton_terms",
    "contextual_protected_terms",
    "context_terms",
    "suppressed_terms",
    "manual_terms",
]
ImprovementSourceType = Literal["finding", "spec_knowledge_suggestion"]
ImprovementTarget = Literal[
    "profile",
    "concept_registry",
    "spec_knowledge",
    "quality_policy",
    "template",
    "issue",
]
ReviewDecisionType = Literal["accept", "reject", "suppress", "defer", "convert_to_issue"]
ImprovementHistoryOutcome = Literal["applied", "skipped", "warning", "validation_error"]
ImprovementPatchAction = Literal[
    "add_alias",
    "add_relation",
    "add_glossary_node",
    "add_rationale_node",
    "suppress_finding",
    "update_profile_term",
    "add_template_pattern",
    "mark_approved",
    "mark_rejected",
    "convert_to_issue",
]


class ImprovementReviewItem(BaseModel):
    review_id: str
    source_type: ImprovementSourceType
    source_id: str
    finding_type: str | None = None
    target_type: ImprovementTarget
    title: str
    summary: str
    recommended_actions: list[ImprovementPatchAction] = Field(default_factory=list)
    related_ast_ids: list[str] = Field(default_factory=list)
    related_fragment_ids: list[str] = Field(default_factory=list)
    target_concept_id: str | None = None
    source_term: str | None = None
    source_concept_ids: list[str] = Field(default_factory=list)
    source_node_id: str | None = None
    payload: dict[str, object] = Field(default_factory=dict)


class ReviewDecision(BaseModel):
    review_id: str
    decision: ReviewDecisionType
    action: ImprovementPatchAction | None = None
    note: str = ""
    target_concept_id: str | None = None
    alias: str | None = None
    rationale_text: str | None = None
    glossary_description: str | None = None
    finding_type: str | None = None
    profile_term_type: ProfileTermType | None = None
    profile_term_value: str | None = None
    template_id: str | None = None
    template_pattern: str | None = None


class ImprovementPatch(BaseModel):
    patch_id: str
    target_type: ImprovementTarget
    action: ImprovementPatchAction
    review_id: str
    source_id: str
    finding_type: str | None = None
    target_concept_id: str | None = None
    alias: str | None = None
    profile_term_type: ProfileTermType | None = None
    profile_term_value: str | None = None
    template_id: str | None = None
    template_pattern: str | None = None
    issue_title: str | None = None
    issue_body: str | None = None
    node_kind: str | None = None
    node_payload: dict[str, object] = Field(default_factory=dict)
    fragment_id: str | None = None
    source_node_id: str | None = None
    related_ast_ids: list[str] = Field(default_factory=list)
    related_fragment_ids: list[str] = Field(default_factory=list)
    reason: str = ""


class ImprovementApplySummary(BaseModel):
    dry_run: bool = True
    applied_patch_ids: list[str] = Field(default_factory=list)
    skipped_patch_ids: list[str] = Field(default_factory=list)
    created_issue_ids: list[str] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rerun_summary: dict[str, object] = Field(default_factory=dict)


class ImprovementHistoryEntry(BaseModel):
    entry_id: str
    patch_id: str
    review_id: str
    action: ImprovementPatchAction
    target_type: ImprovementTarget
    outcome: ImprovementHistoryOutcome
    reason: str = ""
    finding_type: str | None = None
    target_concept_id: str | None = None
    created_issue_id: str | None = None
