from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FindingType = Literal[
    "coverage_gap",
    "missing_error_case",
    "missing_exception",
    "missing_permission_rule",
    "missing_audit_rule",
    "missing_glossary",
    "missing_rationale",
    "unresolved_spec_knowledge",
    "background_without_rule",
    "contradiction",
    "modifier_gap",
    "unparsed_fragment",
    "unresolved_concept",
    "term_inconsistency",
]
FindingSeverity = Literal["info", "warning", "error"]


class AstCoverageSummary(BaseModel):
    """AST 化の coverage 集計。"""

    fragments_total: int = 0
    fragments_with_ast: int = 0
    fragments_without_ast: int = 0
    ast_coverage_rate: float = 0.0
    unresolved_concepts: int = 0
    manual_items: int = 0
    template_match_failure_reasons: dict[str, int] = Field(default_factory=dict)
    spec_knowledge_nodes_total: int = 0
    spec_knowledge_rule_nodes: int = 0
    spec_knowledge_glossary_nodes: int = 0
    spec_knowledge_rationale_nodes: int = 0
    spec_knowledge_unresolved_nodes: int = 0


class AstCoverageMatrixRow(BaseModel):
    """Rule 単位の coverage matrix 行。"""

    rule_id: str
    ast_id: str | None = None
    fragment_id: str | None = None
    target_concept_id: str | None = None
    actor_concept_id: str | None = None
    action_concept_id: str | None = None
    operation_kind: str
    obligation_type: str
    condition_values: list[str] = Field(default_factory=list)
    exception_values: list[str] = Field(default_factory=list)
    result_values: list[str] = Field(default_factory=list)
    modifier_values: dict[str, list[str]] = Field(default_factory=dict)


class AstCoverageMatrix(BaseModel):
    """Matrix 行と軸別の簡易集計。"""

    rows: list[AstCoverageMatrixRow] = Field(default_factory=list)
    counts_by_target: dict[str, int] = Field(default_factory=dict)
    counts_by_action: dict[str, int] = Field(default_factory=dict)
    counts_by_obligation: dict[str, int] = Field(default_factory=dict)


class AstQualityFinding(BaseModel):
    """AST 品質診断の finding。"""

    finding_id: str
    finding_type: FindingType
    severity: FindingSeverity
    target_concept_id: str | None = None
    action: str | None = None
    message: str
    related_ast_ids: list[str] = Field(default_factory=list)
    related_fragment_ids: list[str] = Field(default_factory=list)
    recommended_action: str


class UnparsedFragmentReport(BaseModel):
    """AST 化できなかった fragment の要約。"""

    fragment_id: str
    text: str
    reason: str
    candidate_concepts: list[str] = Field(default_factory=list)
    suggested_next_action: str


class AstReviewSummary(BaseModel):
    """人手確認向けの絞り込み結果。"""

    high_severity_findings: list[AstQualityFinding] = Field(default_factory=list)
    contradiction_candidates: list[AstQualityFinding] = Field(default_factory=list)
    unresolved_important_fragments: list[UnparsedFragmentReport] = Field(default_factory=list)
    manual_items: int = 0
    registry_patch_candidates: list[AstQualityFinding] = Field(default_factory=list)


class AstQualityReport(BaseModel):
    """CLI からまとめて出力しやすい総合レポート。"""

    coverage_summary: AstCoverageSummary
    coverage_matrix: AstCoverageMatrix
    gap_findings: list[AstQualityFinding] = Field(default_factory=list)
    consistency_findings: list[AstQualityFinding] = Field(default_factory=list)
    unparsed_fragments: list[UnparsedFragmentReport] = Field(default_factory=list)
    review_summary: AstReviewSummary
