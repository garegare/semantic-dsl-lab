import json
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.analysis_session_store import AnalysisSessionStore
from semantic_dsl_lab.models.analysis_session import AnalysisSessionConfig, AnalysisSessionRecord
from semantic_dsl_lab.models.resource_bundle import (
    ProfileStack,
    ResolvedResourceBundle,
    ResourceInputOverride,
    ResourceInputOverrides,
    SharedRegistryPathRef,
)


def test_session_store_persists_repo_relative_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_store.ROOT_DIR",
        tmp_path,
    )
    store = AnalysisSessionStore(tmp_path / "sessions")
    session_dir = tmp_path / "sessions" / "managed-spec"
    artifacts_dir = session_dir / "artifacts"
    record = AnalysisSessionRecord(
        session_id="managed-spec",
        source_path=str(tmp_path / "docs" / "requirements-specification.md"),
        source_ref=str(tmp_path / "docs" / "requirements-specification.md"),
        sessions_root=str(tmp_path / "sessions"),
        session_dir=str(session_dir),
        artifacts_dir=str(artifacts_dir),
        created_at="2026-05-10T00:00:00+00:00",
        updated_at="2026-05-10T00:00:00+00:00",
        config=AnalysisSessionConfig(
            resource_bundle=ResolvedResourceBundle(
                profile_stack=ProfileStack(
                    base_profile_path=str(
                        tmp_path / "shared_resources" / "profiles" / "base_profile.json"
                    ),
                    overlay_profile_paths=[
                        str(
                            tmp_path
                            / "shared_resources"
                            / "profiles"
                            / "domains"
                            / "default_domain_profile.json"
                        )
                    ],
                ),
                concepts_path=str(
                    tmp_path / "shared_resources" / "concepts" / "default_concepts.json"
                ),
                results_path=str(
                    tmp_path / "shared_resources" / "results" / "default_results.json"
                ),
                templates_path=str(
                    tmp_path / "shared_resources" / "templates" / "default_templates.json"
                ),
                normalization_dir=str(tmp_path / "shared_resources" / "normalization"),
                concept_registry_ref=SharedRegistryPathRef(
                    path=str(
                        tmp_path
                        / "shared_resources"
                        / "concept_registries"
                        / "default_concept_registry.json"
                    )
                ),
                materialized_registry_view_path=str(
                    tmp_path / "sessions" / "managed-spec" / "tmp_resources" / "registry.json"
                ),
                input_overrides=ResourceInputOverrides(
                    concepts_path=ResourceInputOverride(
                        raw_value=str(
                            tmp_path / "shared_resources" / "concepts" / "default_concepts.json"
                        ),
                        resolved_value=str(
                            tmp_path / "shared_resources" / "concepts" / "default_concepts.json"
                        ),
                        source="saved_bundle",
                    )
                ),
            ),
        ),
    )

    store.write_session_record(record)

    session_payload = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
    assert session_payload["source_path"] == "docs/requirements-specification.md"
    assert session_payload["sessions_root"] == "sessions"
    assert session_payload["config"]["resource_bundle"]["concepts_path"] == (
        "shared_resources/concepts/default_concepts.json"
    )
    assert session_payload["config"]["resource_bundle"]["concept_registry_ref"]["path"] == (
        "shared_resources/concept_registries/default_concept_registry.json"
    )
    assert (
        session_payload["config"]["resource_bundle"]["materialized_registry_view_path"]
        == "sessions/managed-spec/tmp_resources/registry.json"
    )

    loaded = store.load_session_record(session_dir)
    assert loaded.source_path == str(tmp_path / "docs" / "requirements-specification.md")
    assert loaded.sessions_root == str(tmp_path / "sessions")
    assert loaded.config.resource_bundle.concepts_path == str(
        tmp_path / "shared_resources" / "concepts" / "default_concepts.json"
    )
