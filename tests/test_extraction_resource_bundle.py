import json
from pathlib import Path

from semantic_dsl_lab.models.resource_bundle import ProfileStack, ResolvedResourceBundle
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from tests.resource_paths import TEST_RESOURCES_DIR


def test_extraction_pipeline_accepts_document_profile_leaf_with_domain_parent(
    tmp_path: Path,
) -> None:
    profiles_root = tmp_path / "profiles"
    (profiles_root / "domains").mkdir(parents=True)
    (profiles_root / "documents").mkdir(parents=True)
    (profiles_root / "base_profile.json").write_text(
        (TEST_RESOURCES_DIR / "profiles" / "base_profile.json").read_text(encoding="utf-8"),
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

    result = ExtractionPipeline().extract(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
        base_profile_path=profiles_root / "base_profile.json",
        document_profile_path=document_profile_path,
        concepts_path=TEST_RESOURCES_DIR / "concepts" / "login_concepts.json",
        results_path=TEST_RESOURCES_DIR / "results" / "default_results.json",
        templates_path=TEST_RESOURCES_DIR / "templates" / "default_templates.json",
    )

    assert len(result.rules) == 1
    assert result.rules[0].dsl.startswith("WHEN(")


def test_extraction_pipeline_applies_normalization_override_over_saved_bundle(
    tmp_path: Path,
) -> None:
    concepts_path = tmp_path / "concepts.json"
    concepts_path.write_text(
        json.dumps(
            [
                {
                    "concept_id": "C_SYSTEM",
                    "type": "role",
                    "canonical_name": "システム",
                    "aliases": [],
                    "status": "approved",
                },
                {
                    "concept_id": "C_LOCK",
                    "type": "action",
                    "canonical_name": "ロック",
                    "aliases": [],
                    "status": "approved",
                },
                {
                    "concept_id": "C_CREDENTIAL",
                    "type": "entity",
                    "canonical_name": "credential",
                    "aliases": [],
                    "status": "approved",
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    override_normalization_dir = tmp_path / "normalization"
    override_normalization_dir.mkdir()
    (override_normalization_dir / "concept_clusters.json").write_text(
        json.dumps(
            [
                {
                    "cluster_id": "NORM-ENT-CREDENTIAL",
                    "canonical": "credential",
                    "aliases": ["API資格情報"],
                    "targets": ["concept", "extract"],
                    "cluster_type": "entity",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    saved_bundle = ResolvedResourceBundle(
        profile_stack=ProfileStack(
            base_profile_path=str(
                (TEST_RESOURCES_DIR / "profiles" / "base_profile.json").resolve()
            ),
            overlay_profile_paths=[
                str(
                    (
                        TEST_RESOURCES_DIR / "profiles" / "domains" / "login_spec_profile.json"
                    ).resolve()
                )
            ],
        ),
        concepts_path=str(concepts_path.resolve()),
        results_path=str((TEST_RESOURCES_DIR / "results" / "default_results.json").resolve()),
        templates_path=str((TEST_RESOURCES_DIR / "templates" / "default_templates.json").resolve()),
        normalization_dir=str((TEST_RESOURCES_DIR / "normalization").resolve()),
        resolution_sources={},
    )

    default_result = ExtractionPipeline().extract(
        source_ref="S1",
        source_text="システムはAPI資格情報をロックできる。",
        resource_bundle=saved_bundle,
    )
    override_result = ExtractionPipeline().extract(
        source_ref="S1",
        source_text="システムはAPI資格情報をロックできる。",
        resource_bundle=saved_bundle,
        normalization_dir=override_normalization_dir,
    )

    assert not any(
        rule.dsl == "MAY(C_SYSTEM, C_LOCK, C_CREDENTIAL)"
        for rule in default_result.rules
    )
    assert any(rule.dsl == "MAY(C_SYSTEM, C_LOCK, C_CREDENTIAL)" for rule in override_result.rules)
