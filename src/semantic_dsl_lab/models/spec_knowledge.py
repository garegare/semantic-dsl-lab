from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from semantic_dsl_lab.models.link import LinkSource, LinkStatus

SpecKnowledgeKind = Literal[
    "rule",
    "rationale",
    "glossary",
    "assumption",
    "constraint",
    "example",
    "unresolved",
    "note",
    "unknown",
]
SpecKnowledgeStatus = Literal["draft", "needs_review", "approved", "rejected"]


class SpecKnowledgeLink(BaseModel):
    """仕様知識ノード間の関係。"""

    link_id: str
    from_node_id: str
    to_node_id: str
    role: str
    confidence: float = 1.0
    status: LinkStatus = "confirmed"
    source: LinkSource = "heuristic"
    evidence: list[str] = Field(default_factory=list)


class SpecKnowledgeNode(BaseModel):
    """Fragment を一般化した仕様知識の最小単位。"""

    node_id: str
    fragment_id: str
    source_text: str
    kind: SpecKnowledgeKind = "unknown"
    status: SpecKnowledgeStatus = "draft"
    confidence: float = 0.0
    structure: dict[str, Any] | None = None
    concept_ids: list[str] = Field(default_factory=list)
    result_ids: list[str] = Field(default_factory=list)
    modifier_ids: list[str] = Field(default_factory=list)
    source_refs: list[str] = Field(default_factory=list)
    links: list[SpecKnowledgeLink] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    needs_review: bool = False

    @model_validator(mode="after")
    def validate_structure_type(self) -> SpecKnowledgeNode:
        """将来の union 化に備えて structure.type だけは必須にする。"""
        if self.structure is not None and "type" not in self.structure:
            raise ValueError("spec knowledge structure must include 'type'")
        return self


class SpecKnowledgeSummary(BaseModel):
    """仕様知識ノードの集計。"""

    nodes_total: int = 0
    rule_nodes: int = 0
    glossary_nodes: int = 0
    rationale_nodes: int = 0
    unresolved_nodes: int = 0
    nodes_with_ast: int = 0
    nodes_without_ast: int = 0
    needs_review_nodes: int = 0
    counts_by_kind: dict[str, int] = Field(default_factory=dict)
