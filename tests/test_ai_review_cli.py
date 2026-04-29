import json
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main


def _write_bootstrap_review_files(bootstrap_dir: Path) -> None:
    bootstrap_dir.mkdir(parents=True, exist_ok=True)
    (bootstrap_dir / "concept_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "token",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "aliases": ["トークン"],
                    "source_fragment_ids": ["AF-001"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-001:token を共有しないでください。"],
                    "confidence": 0.8,
                    "review_priority": 9,
                },
                {
                    "candidate_id": "CC-002",
                    "surface": "トークン",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "aliases": ["token"],
                    "source_fragment_ids": ["AF-002"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-002:トークンを保護してください。"],
                    "confidence": 0.75,
                    "review_priority": 8,
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "bootstrap_review_items.json").write_text(
        json.dumps(
            [
                {
                    "review_id": "BR-001",
                    "candidate_type": "concept",
                    "candidate_id": "CC-001",
                    "source_text": "token",
                    "suggestion": "token -> C_TOKEN",
                    "review_priority": 9,
                    "warnings": [],
                },
                {
                    "review_id": "BR-002",
                    "candidate_type": "concept",
                    "candidate_id": "CC-002",
                    "source_text": "トークン",
                    "suggestion": "トークン -> C_TOKEN",
                    "review_priority": 8,
                    "warnings": [],
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "candidate_similarities.json").write_text(
        json.dumps(
            [
                {
                    "similarity_id": "CS-001",
                    "left_candidate_id": "CC-001",
                    "right_candidate_id": "CC-002",
                    "relation_type": "alias_candidate",
                    "score": 0.91,
                    "reasons": ["same_normalization_cluster"],
                    "evidence": ["cluster_id:NORM-TOKEN"],
                    "confidence": 0.8,
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "candidate_similarity_groups.json").write_text(
        json.dumps(
            [
                {
                    "group_id": "CSG-001",
                    "candidate_ids": ["CC-001", "CC-002"],
                    "representative_candidate_id": "CC-001",
                    "group_type": "alias_candidate",
                    "score": 0.91,
                    "reasons": ["same_normalization_cluster"],
                    "warnings": [],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def test_build_ai_review_input_cli_outputs_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    output_dir = tmp_path / "ai-review"
    _write_bootstrap_review_files(bootstrap_dir)

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "build-ai-review-input",
            "--bootstrap-dir",
            str(bootstrap_dir),
            "--output-dir",
            str(output_dir),
            "--max-candidates-per-input",
            "10",
        ],
    )

    main()

    assert (output_dir / "ai_review_inputs.json").exists()
    assert (output_dir / "ai_manual_review_items.json").exists()
    assert (output_dir / "ai_review_input_skipped.json").exists()
    assert json.loads((output_dir / "ai_review_input_summary.json").read_text(encoding="utf-8"))


def test_validate_ai_suggestions_cli_outputs_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    review_output_dir = tmp_path / "ai-review"
    validated_output_dir = tmp_path / "validated"
    _write_bootstrap_review_files(bootstrap_dir)

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "build-ai-review-input",
            "--bootstrap-dir",
            str(bootstrap_dir),
            "--output-dir",
            str(review_output_dir),
        ],
    )
    main()

    suggestion_path = tmp_path / "ai_suggestions.json"
    suggestion_path.write_text(
        json.dumps(
            [
                {
                    "batch_id": "AISB-001",
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "suggestions": [
                        {
                            "suggestion_id": "S-001",
                            "suggestion_type": "concept_group",
                            "representative_concept_id": "C_TOKEN",
                            "canonical_name": "token",
                            "type": "entity",
                            "source_candidate_ids": ["CC-001", "CC-002"],
                            "confidence": 0.88,
                            "status": "approved",
                        }
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "validate-ai-suggestions",
            "--input-file",
            str(suggestion_path),
            "--review-input-file",
            str(review_output_dir / "ai_review_inputs.json"),
            "--output-dir",
            str(validated_output_dir),
        ],
    )

    main()

    validated = json.loads(
        (validated_output_dir / "ai_suggestions_validated.json").read_text(encoding="utf-8")
    )
    assert validated[0]["suggestions"][0]["status"] == "needs_review"
    assert (validated_output_dir / "ai_suggestion_validation_summary.json").exists()
