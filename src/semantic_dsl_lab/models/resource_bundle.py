from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

ResolutionSource = Literal["cli", "session", "saved_bundle", "default"]


class ProfileStack(BaseModel):
    """runtime が参照する profile 層の正準入力。"""

    base_profile_path: str
    overlay_profile_paths: list[str] = Field(default_factory=list)


class ResourceInputOverride(BaseModel):
    """単一 resource 項目の未解決 input と採用結果。"""

    raw_value: str | list[str] | None = None
    resolved_value: str | list[str] | None = None
    source: ResolutionSource = "default"


class ResourceInputOverrides(BaseModel):
    """session / CLI が保持する resource override 群。"""

    base_profile_path: ResourceInputOverride | None = None
    overlay_profile_paths: ResourceInputOverride | None = None
    concepts_path: ResourceInputOverride | None = None
    results_path: ResourceInputOverride | None = None
    templates_path: ResourceInputOverride | None = None
    normalization_dir: ResourceInputOverride | None = None
    concept_registry_path: ResourceInputOverride | None = None

    @classmethod
    def from_paths(
        cls,
        *,
        base_profile_path: str | None = None,
        overlay_profile_paths: list[str] | None = None,
        concepts_path: str | None = None,
        results_path: str | None = None,
        templates_path: str | None = None,
        normalization_dir: str | None = None,
        concept_registry_path: str | None = None,
        source: ResolutionSource = "cli",
    ) -> "ResourceInputOverrides":
        return cls(
            base_profile_path=(
                ResourceInputOverride(raw_value=base_profile_path, source=source)
                if base_profile_path is not None
                else None
            ),
            overlay_profile_paths=(
                ResourceInputOverride(raw_value=overlay_profile_paths or [], source=source)
                if overlay_profile_paths is not None
                else None
            ),
            concepts_path=(
                ResourceInputOverride(raw_value=concepts_path, source=source)
                if concepts_path is not None
                else None
            ),
            results_path=(
                ResourceInputOverride(raw_value=results_path, source=source)
                if results_path is not None
                else None
            ),
            templates_path=(
                ResourceInputOverride(raw_value=templates_path, source=source)
                if templates_path is not None
                else None
            ),
            normalization_dir=(
                ResourceInputOverride(raw_value=normalization_dir, source=source)
                if normalization_dir is not None
                else None
            ),
            concept_registry_path=(
                ResourceInputOverride(raw_value=concept_registry_path, source=source)
                if concept_registry_path is not None
                else None
            ),
        )


class NoConceptRegistryRef(BaseModel):
    kind: Literal["none"] = "none"


class SharedRegistryPathRef(BaseModel):
    kind: Literal["shared_registry_path"] = "shared_registry_path"
    path: str


class SessionRegistryPatchManifestRef(BaseModel):
    kind: Literal["session_registry_patch_manifest"] = "session_registry_patch_manifest"
    manifest_path: str


ConceptRegistryRef = NoConceptRegistryRef | SharedRegistryPathRef | SessionRegistryPatchManifestRef


class ResolvedResourceBundle(BaseModel):
    """resolver が組み立てる runtime resource 文脈。"""

    profile_stack: ProfileStack
    concepts_path: str
    results_path: str
    templates_path: str
    normalization_dir: str
    concept_registry_ref: ConceptRegistryRef = Field(default_factory=NoConceptRegistryRef)
    materialized_registry_view_path: str | None = None
    resolved_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    resolution_sources: dict[str, ResolutionSource] = Field(default_factory=dict)
    input_overrides: ResourceInputOverrides = Field(default_factory=ResourceInputOverrides)

    @property
    def overlay_profile_paths(self) -> list[str]:
        return list(self.profile_stack.overlay_profile_paths)
