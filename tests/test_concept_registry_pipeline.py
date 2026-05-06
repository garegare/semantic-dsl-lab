import json
from pathlib import Path

from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


def test_pipeline_prefers_registry_concept_id_for_ast(tmp_path: Path) -> None:
    concepts_path = tmp_path / "concepts.json"
    registry_path = tmp_path / "registry.json"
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
                    "concept_id": "C_AUTO_API_CREDENTIAL",
                    "type": "entity",
                    "canonical_name": "API資格情報",
                    "aliases": [],
                    "status": "approved",
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    registry_path.write_text(
        json.dumps(
            {
                "registry_id": "api_security_concept_registry",
                "version": "2026-05-01",
                "concepts": [
                    {
                        "concept_id": "C_CREDENTIAL",
                        "canonical_name": "認証資格情報",
                        "type": "entity",
                        "aliases": ["API資格情報"],
                        "status": "active",
                        "description": "",
                        "source_refs": [],
                        "created_from": [],
                        "updated_at": "2026-05-01",
                    }
                ],
                "relations": [],
                "merge_blocks": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = ExtractionPipeline().extract(
        source_ref="S1",
        source_text="システムはAPI資格情報をロックできる。",
        concepts_path=concepts_path,
        concept_registry_path=registry_path,
    )

    assert len(result.rules) == 1
    assert result.rules[0].dsl == "MAY(C_SYSTEM, C_LOCK, C_CREDENTIAL)"


def test_pipeline_warns_when_deprecated_registry_concept_is_used(tmp_path: Path) -> None:
    concepts_path = tmp_path / "concepts.json"
    registry_path = tmp_path / "registry.json"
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
                    "concept_id": "C_ACCOUNT",
                    "type": "entity",
                    "canonical_name": "アカウント",
                    "aliases": [],
                    "status": "approved",
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    registry_path.write_text(
        json.dumps(
            {
                "registry_id": "api_security_concept_registry",
                "version": "2026-05-01",
                "concepts": [
                    {
                        "concept_id": "C_SYSTEM",
                        "canonical_name": "システム",
                        "type": "role",
                        "aliases": [],
                        "status": "active",
                        "description": "",
                        "source_refs": [],
                        "created_from": [],
                        "updated_at": "2026-05-01",
                    },
                    {
                        "concept_id": "C_LOCK",
                        "canonical_name": "ロック",
                        "type": "action",
                        "aliases": [],
                        "status": "active",
                        "description": "",
                        "source_refs": [],
                        "created_from": [],
                        "updated_at": "2026-05-01",
                    },
                    {
                        "concept_id": "C_ACCOUNT",
                        "canonical_name": "アカウント",
                        "type": "entity",
                        "aliases": [],
                        "status": "deprecated",
                        "description": "",
                        "source_refs": [],
                        "created_from": [],
                        "updated_at": "2026-05-01",
                    },
                ],
                "relations": [],
                "merge_blocks": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = ExtractionPipeline().extract(
        source_ref="S1",
        source_text="システムはアカウントをロックできる。",
        concepts_path=concepts_path,
        concept_registry_path=registry_path,
    )

    assert len(result.rules) == 1
    assert any(
        "deprecated_concept_in_ast:C_ACCOUNT" in reason
        for item in result.review_queue
        for reason in item.reasons
    )
