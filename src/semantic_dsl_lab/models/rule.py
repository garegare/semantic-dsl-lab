from typing import Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.ast import AstNode

RuleStatus = Literal["draft", "needs_review", "approved", "rejected"]


class Rule(BaseModel):
    """AST を中核に持つ保存単位。"""

    rule_id: str
    source_ref: str
    source_refs: list[str] = Field(default_factory=list)
    source_text: str
    fragment_id: str | None = None
    fragment_key: str | None = None
    source_fingerprint: str | None = None
    ast_id: str | None = None
    ast_key: str | None = None
    ast: AstNode
    dsl: str = ""
    confidence: float = 0.0
    status: RuleStatus = "draft"
    unresolved: list[str] = Field(default_factory=list)
    generated_text: str = ""
    stage1_link_ids: list[str] = Field(default_factory=list)
