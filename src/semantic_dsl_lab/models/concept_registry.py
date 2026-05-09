from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.concept import ConceptType

RegistryConceptStatus = Literal["active", "deprecated", "pending"]
RegistryRelationType = Literal[
    "not_alias",
    "parent_child",
    "related",
    "replaced_by",
    "deprecated_reason",
]


class RegistryConcept(BaseModel):
    """Concept Registry に保存する承認済み概念。"""

    concept_id: str
    canonical_name: str
    type: ConceptType
    aliases: list[str] = Field(default_factory=list)
    status: RegistryConceptStatus = "active"
    description: str = ""
    source_refs: list[str] = Field(default_factory=list)
    created_from: list[str] = Field(default_factory=list)
    updated_at: str


class RegistryRelation(BaseModel):
    """Concept 間の明示関係。"""

    left_concept_id: str
    right_concept_id: str
    relation_type: RegistryRelationType
    reason: str = ""


class RegistryMergeBlock(BaseModel):
    """自動 merge を抑止する concept 組。"""

    left_concept_id: str
    right_concept_id: str
    reason: str = ""


class ConceptRegistry(BaseModel):
    """複数文書横断で育てる concept の正本。"""

    registry_id: str
    version: str
    concepts: list[RegistryConcept] = Field(default_factory=list)
    relations: list[RegistryRelation] = Field(default_factory=list)
    merge_blocks: list[RegistryMergeBlock] = Field(default_factory=list)


class ResolvedConcept(BaseModel):
    """Registry 解決結果。"""

    candidate_id: str
    surface: str
    local_concept_id: str = ""
    resolved_concept_id: str
    resolution_reason: str
    confidence: float
    blocked_by_merge_guard: bool = False
