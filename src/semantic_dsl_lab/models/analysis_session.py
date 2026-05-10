from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.resource_bundle import (
    NoConceptRegistryRef,
    ProfileStack,
    ResolvedResourceBundle,
    ResourceInputOverrides,
    SharedRegistryPathRef,
)

AnalysisSessionStatus = Literal["active", "completed"]
AnalysisSourceKind = Literal["file"]
AnalysisDecisionStatus = Literal["approved", "edited", "rejected"]


class AnalysisSessionConfig(BaseModel):
    resource_bundle: ResolvedResourceBundle
    input_overrides: ResourceInputOverrides = Field(default_factory=ResourceInputOverrides)
    concept_seed: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _upgrade_legacy_fields(cls, value: Any) -> Any:
        if not isinstance(value, dict) or "resource_bundle" in value:
            return value
        base_profile = str(
            Path(
                value.get("base_profile") or RESOURCES_DIR / "profiles" / "base_profile.json"
            ).expanduser().resolve()
        )
        document_profile = str(
            Path(
                value.get("document_profile")
                or RESOURCES_DIR / "profiles" / "domains" / "default_domain_profile.json"
            ).expanduser().resolve()
        )
        concepts = str(
            Path(
                value.get("concepts") or RESOURCES_DIR / "concepts" / "default_concepts.json"
            ).expanduser().resolve()
        )
        results = str(
            Path(
                value.get("results") or RESOURCES_DIR / "results" / "default_results.json"
            ).expanduser().resolve()
        )
        templates = str(
            Path(
                value.get("templates") or RESOURCES_DIR / "templates" / "default_templates.json"
            ).expanduser().resolve()
        )
        normalization_dir = str(
            Path(
                value.get("normalization_dir") or RESOURCES_DIR / "normalization"
            ).expanduser().resolve()
        )
        registry_path = value.get("concept_registry")
        resolved_registry_path = (
            str(Path(registry_path).expanduser().resolve()) if registry_path else None
        )
        registry_ref = (
            SharedRegistryPathRef(path=resolved_registry_path)
            if resolved_registry_path
            else NoConceptRegistryRef()
        )
        return {
            "resource_bundle": ResolvedResourceBundle(
                profile_stack=ProfileStack(
                    base_profile_path=base_profile,
                    overlay_profile_paths=[document_profile],
                ),
                concepts_path=concepts,
                results_path=results,
                templates_path=templates,
                normalization_dir=normalization_dir,
                concept_registry_ref=registry_ref,
                materialized_registry_view_path=resolved_registry_path,
                resolution_sources={
                    "base_profile_path": "saved_bundle",
                    "overlay_profile_paths": "saved_bundle",
                    "concepts_path": "saved_bundle",
                    "results_path": "saved_bundle",
                    "templates_path": "saved_bundle",
                    "normalization_dir": "saved_bundle",
                    "concept_registry_path": "saved_bundle" if registry_path else "default",
                },
                input_overrides=ResourceInputOverrides(),
            ).model_dump(mode="json"),
            "input_overrides": value.get("input_overrides", {}),
            "concept_seed": value.get("concept_seed"),
        }


class AnalysisSessionRecord(BaseModel):
    session_id: str
    source_path: str
    source_kind: AnalysisSourceKind = "file"
    source_ref: str
    sessions_root: str
    session_dir: str
    artifacts_dir: str
    created_at: str
    updated_at: str
    status: AnalysisSessionStatus = "active"
    current_review_index: int = 0
    total_review_items: int = 0
    completed_review_items: int = 0
    config: AnalysisSessionConfig


class AnalysisReviewDecision(BaseModel):
    review_id: str
    candidate_id: str
    local_concept_id: str = ""
    decision_key: str = ""
    group_id: str | None = None
    status: AnalysisDecisionStatus
    action: str
    reviewer_note: str = ""
    updated_at: str


class AnalysisDecisionStore(BaseModel):
    decisions: list[AnalysisReviewDecision] = Field(default_factory=list)
