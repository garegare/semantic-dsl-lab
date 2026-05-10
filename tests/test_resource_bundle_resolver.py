import json
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.resource_bundle import (
    ProfileStack,
    ResolvedResourceBundle,
    ResourceInputOverrides,
)
from semantic_dsl_lab.services.resource_bundle_resolver import ResourceBundleResolver


def test_resource_bundle_resolver_uses_defaults_when_overrides_absent() -> None:
    bundle = ResourceBundleResolver().resolve()

    assert bundle.profile_stack.base_profile_path == str(
        (RESOURCES_DIR / "profiles" / "base_profile.json").resolve()
    )
    assert bundle.profile_stack.overlay_profile_paths == [
        str((RESOURCES_DIR / "profiles" / "domains" / "default_domain_profile.json").resolve())
    ]
    assert bundle.normalization_dir == str((RESOURCES_DIR / "normalization").resolve())
    assert bundle.materialized_registry_view_path is None
    assert bundle.resolution_sources["normalization_dir"] == "default"


def test_resource_bundle_resolver_prefers_saved_bundle_until_override(tmp_path: Path) -> None:
    saved_bundle = ResolvedResourceBundle(
        profile_stack=ProfileStack(
            base_profile_path=str(tmp_path / "saved-base.json"),
            overlay_profile_paths=[str(tmp_path / "saved-document.json")],
        ),
        concepts_path=str(tmp_path / "saved-concepts.json"),
        results_path=str(tmp_path / "saved-results.json"),
        templates_path=str(tmp_path / "saved-templates.json"),
        normalization_dir=str(tmp_path / "saved-normalization"),
        resolution_sources={},
    )

    bundle = ResourceBundleResolver().resolve(saved_bundle=saved_bundle)
    override_bundle = ResourceBundleResolver().resolve(
        saved_bundle=saved_bundle,
        input_overrides=ResourceInputOverrides.from_paths(
            normalization_dir=str(tmp_path / "override-normalization")
        ),
    )

    assert bundle.normalization_dir == str(tmp_path / "saved-normalization")
    assert bundle.resolution_sources["normalization_dir"] == "saved_bundle"
    assert override_bundle.normalization_dir == str((tmp_path / "override-normalization").resolve())
    assert override_bundle.resolution_sources["normalization_dir"] == "cli"


def test_resource_bundle_resolver_binds_registry_path_to_materialized_view(
    tmp_path: Path,
) -> None:
    registry_path = tmp_path / "concept_registry.json"
    registry_path.write_text('{"concepts": [], "aliases": []}', encoding="utf-8")

    bundle = ResourceBundleResolver().resolve(
        input_overrides=ResourceInputOverrides.from_paths(
            concept_registry_path=str(registry_path)
        )
    )

    assert bundle.concept_registry_ref.kind == "shared_registry_path"
    assert bundle.materialized_registry_view_path == str(registry_path.resolve())
    assert bundle.resolution_sources["concept_registry_path"] == "cli"


def test_resource_bundle_resolver_expands_leaf_profile_to_overlay_chain(tmp_path: Path) -> None:
    profiles_root = tmp_path / "profiles"
    (profiles_root / "domains").mkdir(parents=True)
    (profiles_root / "documents").mkdir(parents=True)
    (profiles_root / "base_profile.json").write_text(
        (RESOURCES_DIR / "profiles" / "base_profile.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    domain_profile_path = profiles_root / "domains" / "domain_profile.json"
    domain_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "domain_profile",
                "profile_type": "domain",
                "extends": "base_profile",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    document_profile_path = profiles_root / "documents" / "document_profile.json"
    document_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "document_profile",
                "profile_type": "document",
                "extends": "domain_profile",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    bundle = ResourceBundleResolver().resolve(
        input_overrides=ResourceInputOverrides.from_paths(
            base_profile_path=str(profiles_root / "base_profile.json"),
            overlay_profile_paths=[str(document_profile_path)],
        )
    )

    assert bundle.profile_stack.overlay_profile_paths == [
        str(domain_profile_path.resolve()),
        str(document_profile_path.resolve()),
    ]
