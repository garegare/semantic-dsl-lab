from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.resource_bundle import (
    ConceptRegistryRef,
    NoConceptRegistryRef,
    ProfileStack,
    ResolutionSource,
    ResolvedResourceBundle,
    ResourceInputOverride,
    ResourceInputOverrides,
    SharedRegistryPathRef,
)
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository


class ResourceBundleResolver:
    """runtime resource 文脈を一度だけ解決する resolver。"""

    DEFAULT_BASE_PROFILE = RESOURCES_DIR / "profiles" / "base_profile.json"
    DEFAULT_OVERLAY_PROFILE = RESOURCES_DIR / "profiles" / "domains" / "default_domain_profile.json"
    DEFAULT_CONCEPTS = RESOURCES_DIR / "concepts" / "default_concepts.json"
    DEFAULT_RESULTS = RESOURCES_DIR / "results" / "default_results.json"
    DEFAULT_TEMPLATES = RESOURCES_DIR / "templates" / "default_templates.json"
    DEFAULT_NORMALIZATION_DIR = RESOURCES_DIR / "normalization"

    def __init__(self, profile_repository: ProfileRepository | None = None) -> None:
        self.profile_repository = profile_repository or ProfileRepository()

    def resolve(
        self,
        *,
        input_overrides: ResourceInputOverrides | None = None,
        saved_bundle: ResolvedResourceBundle | None = None,
    ) -> ResolvedResourceBundle:
        overrides = input_overrides or ResourceInputOverrides()
        resolution_sources: dict[str, ResolutionSource] = {}

        base_profile_path = self._resolve_scalar(
            field_name="base_profile_path",
            override=overrides.base_profile_path,
            saved_value=(
                saved_bundle.profile_stack.base_profile_path
                if saved_bundle is not None
                else None
            ),
            default_value=str(self.DEFAULT_BASE_PROFILE),
            resolution_sources=resolution_sources,
        )
        overlay_profile_paths = self._resolve_list(
            field_name="overlay_profile_paths",
            override=overrides.overlay_profile_paths,
            saved_value=(
                saved_bundle.profile_stack.overlay_profile_paths
                if saved_bundle is not None
                else None
            ),
            default_value=[str(self.DEFAULT_OVERLAY_PROFILE)],
            resolution_sources=resolution_sources,
        )
        concepts_path = self._resolve_scalar(
            field_name="concepts_path",
            override=overrides.concepts_path,
            saved_value=saved_bundle.concepts_path if saved_bundle is not None else None,
            default_value=str(self.DEFAULT_CONCEPTS),
            resolution_sources=resolution_sources,
        )
        results_path = self._resolve_scalar(
            field_name="results_path",
            override=overrides.results_path,
            saved_value=saved_bundle.results_path if saved_bundle is not None else None,
            default_value=str(self.DEFAULT_RESULTS),
            resolution_sources=resolution_sources,
        )
        templates_path = self._resolve_scalar(
            field_name="templates_path",
            override=overrides.templates_path,
            saved_value=saved_bundle.templates_path if saved_bundle is not None else None,
            default_value=str(self.DEFAULT_TEMPLATES),
            resolution_sources=resolution_sources,
        )
        normalization_dir = self._resolve_scalar(
            field_name="normalization_dir",
            override=overrides.normalization_dir,
            saved_value=saved_bundle.normalization_dir if saved_bundle is not None else None,
            default_value=str(self.DEFAULT_NORMALIZATION_DIR),
            resolution_sources=resolution_sources,
        )
        registry_path = self._resolve_optional_scalar(
            field_name="concept_registry_path",
            override=overrides.concept_registry_path,
            saved_value=self._registry_path_from_bundle(saved_bundle),
            resolution_sources=resolution_sources,
        )
        concept_registry_ref = (
            self._resolve_registry_ref(
                override=overrides.concept_registry_path,
                saved_bundle=saved_bundle,
                resolved_registry_path=registry_path,
            )
        )
        overlay_profile_paths = self._expand_overlay_paths(
            base_profile_path=base_profile_path,
            overlay_profile_paths=overlay_profile_paths,
        )

        resolved_overrides = ResourceInputOverrides(
            base_profile_path=self._bind_resolved(
                overrides.base_profile_path,
                base_profile_path,
                resolution_sources["base_profile_path"],
            ),
            overlay_profile_paths=self._bind_resolved(
                overrides.overlay_profile_paths,
                overlay_profile_paths,
                resolution_sources["overlay_profile_paths"],
            ),
            concepts_path=self._bind_resolved(
                overrides.concepts_path,
                concepts_path,
                resolution_sources["concepts_path"],
            ),
            results_path=self._bind_resolved(
                overrides.results_path,
                results_path,
                resolution_sources["results_path"],
            ),
            templates_path=self._bind_resolved(
                overrides.templates_path,
                templates_path,
                resolution_sources["templates_path"],
            ),
            normalization_dir=self._bind_resolved(
                overrides.normalization_dir,
                normalization_dir,
                resolution_sources["normalization_dir"],
            ),
            concept_registry_path=self._bind_resolved(
                overrides.concept_registry_path,
                registry_path,
                resolution_sources["concept_registry_path"],
            ),
        )

        return ResolvedResourceBundle(
            profile_stack=ProfileStack(
                base_profile_path=base_profile_path,
                overlay_profile_paths=overlay_profile_paths,
            ),
            concepts_path=concepts_path,
            results_path=results_path,
            templates_path=templates_path,
            normalization_dir=normalization_dir,
            concept_registry_ref=concept_registry_ref,
            materialized_registry_view_path=registry_path,
            resolution_sources=resolution_sources,
            input_overrides=resolved_overrides,
        )

    def _expand_overlay_paths(
        self,
        *,
        base_profile_path: str,
        overlay_profile_paths: list[str],
    ) -> list[str]:
        if not overlay_profile_paths:
            return []
        try:
            base_profile = self.profile_repository.load_base(Path(base_profile_path))
        except FileNotFoundError:
            return overlay_profile_paths
        seen_profile_ids: set[str] = set()
        expanded_paths: list[str] = []
        for overlay_path_str in overlay_profile_paths:
            overlay_path = Path(overlay_path_str)
            try:
                profiles_root = self.profile_repository.infer_profiles_root(overlay_path)
                profile_index = self.profile_repository.index_profiles(profiles_root)
                current = self.profile_repository.load_resolvable(overlay_path)
            except FileNotFoundError:
                return overlay_profile_paths
            chain: list[str] = [str(overlay_path.resolve())]
            while current.extends is not None and current.extends != base_profile.profile_id:
                parent_path = profile_index.get(current.extends)
                if parent_path is None:
                    raise ValueError(f"unknown parent profile: {current.extends}")
                chain.append(str(parent_path.resolve()))
                current = self.profile_repository.load_resolvable(parent_path)
            for resolved_path in reversed(chain):
                profile = self.profile_repository.load_resolvable(Path(resolved_path))
                if profile.profile_id in seen_profile_ids:
                    continue
                seen_profile_ids.add(profile.profile_id)
                expanded_paths.append(resolved_path)
        return expanded_paths

    @staticmethod
    def _resolve_registry_ref(
        *,
        override: ResourceInputOverride | None,
        saved_bundle: ResolvedResourceBundle | None,
        resolved_registry_path: str | None,
    ) -> ConceptRegistryRef:
        if override is None and saved_bundle is not None:
            return saved_bundle.concept_registry_ref
        if resolved_registry_path is not None:
            return SharedRegistryPathRef(path=resolved_registry_path)
        return NoConceptRegistryRef()

    @staticmethod
    def _registry_path_from_bundle(saved_bundle: ResolvedResourceBundle | None) -> str | None:
        if saved_bundle is None:
            return None
        registry_ref = saved_bundle.concept_registry_ref
        if isinstance(registry_ref, SharedRegistryPathRef):
            return registry_ref.path
        return saved_bundle.materialized_registry_view_path

    @staticmethod
    def _resolve_scalar(
        *,
        field_name: str,
        override: ResourceInputOverride | None,
        saved_value: str | None,
        default_value: str,
        resolution_sources: dict[str, ResolutionSource],
    ) -> str:
        if override is not None and isinstance(override.raw_value, str):
            resolution_sources[field_name] = override.source
            return str(Path(override.raw_value).expanduser().resolve())
        if saved_value is not None:
            resolution_sources[field_name] = "saved_bundle"
            return saved_value
        resolution_sources[field_name] = "default"
        return str(Path(default_value).expanduser().resolve())

    @staticmethod
    def _resolve_optional_scalar(
        *,
        field_name: str,
        override: ResourceInputOverride | None,
        saved_value: str | None,
        resolution_sources: dict[str, ResolutionSource],
    ) -> str | None:
        if override is not None and isinstance(override.raw_value, str) and override.raw_value:
            resolution_sources[field_name] = override.source
            return str(Path(override.raw_value).expanduser().resolve())
        if saved_value is not None:
            resolution_sources[field_name] = "saved_bundle"
            return saved_value
        resolution_sources[field_name] = "default"
        return None

    @staticmethod
    def _resolve_list(
        *,
        field_name: str,
        override: ResourceInputOverride | None,
        saved_value: list[str] | None,
        default_value: list[str],
        resolution_sources: dict[str, ResolutionSource],
    ) -> list[str]:
        if override is not None and isinstance(override.raw_value, list):
            resolution_sources[field_name] = override.source
            return [
                str(Path(value).expanduser().resolve())
                for value in override.raw_value
                if isinstance(value, str) and value
            ]
        if saved_value is not None:
            resolution_sources[field_name] = "saved_bundle"
            return list(saved_value)
        resolution_sources[field_name] = "default"
        return [str(Path(value).expanduser().resolve()) for value in default_value]

    @staticmethod
    def _bind_resolved(
        override: ResourceInputOverride | None,
        resolved_value: str | list[str] | None,
        source: ResolutionSource,
    ) -> ResourceInputOverride | None:
        if override is None and source == "default":
            return None
        raw_value = None if override is None else override.raw_value
        return ResourceInputOverride(
            raw_value=raw_value,
            resolved_value=resolved_value,
            source=source,
        )
