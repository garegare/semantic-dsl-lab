from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.concept import ConceptType
from semantic_dsl_lab.models.concept_registry import RegistryRelationType

RegistryPatchAction = Literal[
    "create_concept",
    "add_alias",
    "add_relation",
    "add_merge_block",
]
RegistryPatchStatus = Literal["approved", "needs_review"]


class RegistryPatch(BaseModel):
    """Concept Registry 更新用 patch。"""

    patch_id: str
    action: RegistryPatchAction
    concept_id: str | None = None
    canonical_name: str | None = None
    type: ConceptType | None = None
    aliases: list[str] = Field(default_factory=list)
    left_concept_id: str | None = None
    right_concept_id: str | None = None
    relation_type: RegistryRelationType | None = None
    reason: str = ""
    source_candidate_ids: list[str] = Field(default_factory=list)
    source_refs: list[str] = Field(default_factory=list)
    status: RegistryPatchStatus = "approved"
