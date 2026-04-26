from typing import Literal

from pydantic import BaseModel, Field


ConceptType = Literal[
    "entity",
    "role",
    "action",
    "event",
    "state",
    "attribute",
    "result",
    "value",
    "modifier",
]

StatusType = Literal["draft", "needs_review", "approved", "rejected"]


class Concept(BaseModel):
    """概念辞書の1エントリ。"""
    concept_id: str
    type: ConceptType
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    description: str = ""
    parent_concept_id: str | None = None
    status: StatusType = "approved"
    source_refs: list[str] = Field(default_factory=list)
