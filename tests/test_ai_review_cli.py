import json
from pathlib import Path
from typing import Any

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.bootstrap import AICandidateLLMRawResponse, AICandidateReviewInput
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionResult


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
    assert (output_dir / "ai_merge_review_inputs.json").exists()
    assert (output_dir / "ai_split_review_inputs.json").exists()
    assert (output_dir / "ai_context_review_items.json").exists()
    assert (output_dir / "ai_singleton_candidate_items.json").exists()
    assert (output_dir / "ai_suppressed_items.json").exists()
    assert (output_dir / "ai_product_conflict_items.json").exists()
    assert (output_dir / "ai_manual_review_items.json").exists()
    assert (output_dir / "ai_review_input_skipped.json").exists()
    assert (output_dir / "ai_review_queue_summary.json").exists()
    summary = json.loads((output_dir / "ai_review_input_summary.json").read_text(encoding="utf-8"))
    assert "unique_skipped_candidates" in summary
    assert "skipped_reason_counts" in summary
    assert "unique_skipped_reason_counts" in summary
    assert "manual_reason_counts" in summary


def test_build_ai_review_input_cli_uses_profile_contextual_merge_blocklist(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    output_dir = tmp_path / "ai-review"
    document_profile_path = tmp_path / "document_profile.json"
    bootstrap_dir.mkdir(parents=True, exist_ok=True)
    (bootstrap_dir / "concept_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "認証",
                    "suggested_concept_id": "C_AUTH",
                    "suggested_type": "entity",
                    "aliases": [],
                    "source_fragment_ids": ["AF-001"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-001:認証 を使用します。"],
                    "roles": ["context", "target"],
                    "confidence": 0.7,
                    "review_priority": 6,
                    "warnings": [
                        {
                            "warning_id": "W-001",
                            "candidate_id": "CC-001",
                            "fragment_id": "AF-001",
                            "warning_label": "reference_derived_candidate",
                            "message": "reference",
                        }
                    ],
                }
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
                    "source_text": "認証",
                    "suggestion": "認証 -> C_AUTH",
                    "review_priority": 6,
                    "warnings": [
                        {
                            "warning_id": "W-001",
                            "candidate_id": "CC-001",
                            "fragment_id": "AF-001",
                            "warning_label": "reference_derived_candidate",
                            "message": "reference",
                        }
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "candidate_similarities.json").write_text("[]", encoding="utf-8")
    (bootstrap_dir / "candidate_similarity_groups.json").write_text("[]", encoding="utf-8")
    document_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "doc",
                "profile_type": "document",
                "extends": "base_profile",
                "rules": [],
                "ai_candidate_review": {
                    "contextual_merge_blocklist": ["認証"],
                },
                "status": "draft",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "build-ai-review-input",
            "--bootstrap-dir",
            str(bootstrap_dir),
            "--output-dir",
            str(output_dir),
            "--document-profile",
            str(document_profile_path),
        ],
    )

    main()

    context_items = json.loads(
        (output_dir / "ai_context_review_items.json").read_text(encoding="utf-8")
    )
    manual_items = json.loads(
        (output_dir / "ai_manual_review_items.json").read_text(encoding="utf-8")
    )
    summary = json.loads((output_dir / "ai_review_input_summary.json").read_text(encoding="utf-8"))
    assert [item["candidates"][0]["surface"] for item in context_items] == ["認証"]
    assert manual_items == []
    assert summary["effective_profile"]["effective_profile_id"] == "doc"
    assert summary["effective_profile"]["source_profile_ids"] == ["base_profile", "doc"]


def test_build_ai_review_input_summary_counts_unique_skipped_candidates(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    output_dir = tmp_path / "ai-review"
    _write_bootstrap_review_files(bootstrap_dir)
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
                    "warnings": [],
                },
                {
                    "candidate_id": "CC-002",
                    "surface": "access token",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "aliases": [],
                    "source_fragment_ids": ["AF-001"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-001:access token を保護してください。"],
                    "confidence": 0.75,
                    "review_priority": 8,
                    "parent_candidate_id": "CC-001",
                    "candidate_relation": "part_of",
                    "warnings": [],
                },
                {
                    "candidate_id": "CC-003",
                    "surface": "認証資格情報を安全に保管する",
                    "suggested_concept_id": "C_HEADING",
                    "suggested_type": "entity",
                    "aliases": [],
                    "source_fragment_ids": ["AF-001"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-001:認証資格情報を安全に保管する"],
                    "confidence": 0.5,
                    "review_priority": 0,
                    "warnings": [
                        {
                            "warning_id": "W-003",
                            "candidate_id": "CC-003",
                            "fragment_id": "AF-001",
                            "warning_label": "heading_sentence_candidate",
                            "message": "heading",
                        }
                    ],
                },
                {
                    "candidate_id": "CC-004",
                    "surface": "secret",
                    "suggested_concept_id": "C_SECRET",
                    "suggested_type": "entity",
                    "aliases": [],
                    "source_fragment_ids": ["AF-004"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-004:secret を保護してください。"],
                    "confidence": 0.6,
                    "review_priority": 7,
                    "warnings": [],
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
                    "source_text": "access token",
                    "suggestion": "access token -> C_TOKEN",
                    "review_priority": 8,
                    "warnings": [],
                },
                {
                    "review_id": "BR-003",
                    "candidate_type": "concept",
                    "candidate_id": "CC-003",
                    "source_text": "認証資格情報を安全に保管する",
                    "suggestion": "heading",
                    "review_priority": 0,
                    "warnings": [
                        {
                            "warning_id": "W-003",
                            "candidate_id": "CC-003",
                            "fragment_id": "AF-001",
                            "warning_label": "heading_sentence_candidate",
                            "message": "heading",
                        }
                    ],
                },
                {
                    "review_id": "BR-004",
                    "candidate_type": "concept",
                    "candidate_id": "CC-004",
                    "source_text": "secret",
                    "suggestion": "secret -> C_SECRET",
                    "review_priority": 7,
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
                    "relation_type": "parent_child_candidate",
                    "score": 0.91,
                    "reasons": ["token_family"],
                    "evidence": [],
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
                    "group_type": "parent_child_candidate",
                    "score": 0.91,
                    "reasons": ["token_family"],
                    "warnings": [],
                },
                {
                    "group_id": "CSG-002",
                    "candidate_ids": ["CC-003", "CC-004"],
                    "representative_candidate_id": "CC-004",
                    "group_type": "needs_review",
                    "score": 0.3,
                    "reasons": ["weak_group"],
                    "warnings": [],
                },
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

    summary = json.loads((output_dir / "ai_review_input_summary.json").read_text(encoding="utf-8"))
    assert summary["unique_skipped_candidates"] == 2
    assert summary["skipped_reason_counts"]["context_hint_only"] >= 1
    assert summary["skipped_reason_counts"]["protected_singleton"] == 1
    assert summary["unique_skipped_reason_counts"]["context_hint_only"] == 1
    assert summary["unique_skipped_reason_counts"]["protected_singleton"] == 1
    assert summary["singleton_reason_counts"]["protected_singleton"] == 1
    queue_summary = json.loads(
        (output_dir / "ai_review_queue_summary.json").read_text(encoding="utf-8")
    )
    assert "merge_inputs" in queue_summary
    assert "queue_reason_counts" in queue_summary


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


def test_run_ai_candidate_review_cli_with_mock_backend_outputs_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "token",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-002",
                            "surface": "トークン",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--max-inputs",
            "1",
        ],
    )

    main()

    assert (output_dir / "ai_llm_raw_responses.json").exists()
    assert (output_dir / "ai_suggestions_repaired.json").exists()
    assert (output_dir / "ai_suggestions_validated.json").exists()
    assert (output_dir / "ai_suggestion_validation_summary.json").exists()
    assert (output_dir / "ai_llm_run_summary.json").exists()
    summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    validation_summary = json.loads(
        (output_dir / "ai_suggestion_validation_summary.json").read_text(encoding="utf-8")
    )
    assert summary["backend"] == "mock"
    assert summary["validation_valid_batches"] == 1
    assert summary["semantic_guard_applied_suggestions"] == 0
    assert validation_summary["semantic_guard_applied_suggestions"] == 0
    assert validation_summary["machine_notes_generated"] == 1


def test_run_ai_candidate_review_cli_filters_default_to_merge_and_split(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "queue_type": "merge",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "token",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-002",
                            "surface": "トークン",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                    ],
                },
                {
                    "input_id": "AIRI-002",
                    "group_id": "CSG-002",
                    "task": "task",
                    "queue_type": "context",
                    "candidates": [
                        {
                            "candidate_id": "CC-003",
                            "surface": "コード",
                            "suggested_concept_id": "C_CODE",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-004",
                            "surface": "使用",
                            "suggested_concept_id": "C_USAGE",
                            "suggested_type": "entity",
                        },
                    ],
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    assert summary["inputs_requested"] == 1


def test_run_ai_candidate_review_cli_filters_by_queue_option(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "queue_type": "merge",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "token",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-002",
                            "surface": "トークン",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                    ],
                },
                {
                    "input_id": "AIRI-002",
                    "group_id": "CSG-002",
                    "task": "task",
                    "queue_type": "split",
                    "candidates": [
                        {
                            "candidate_id": "CC-003",
                            "surface": "REST API",
                            "suggested_concept_id": "C_REST_API",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-004",
                            "surface": "REST",
                            "suggested_concept_id": "C_REST",
                            "suggested_type": "entity",
                        },
                    ],
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--queue",
            "split",
        ],
    )

    main()

    summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    assert summary["inputs_requested"] == 0


def test_run_ai_candidate_review_cli_includes_split_with_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "queue_type": "split",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "REST API",
                            "suggested_concept_id": "C_REST_API",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-002",
                            "surface": "REST",
                            "suggested_concept_id": "C_REST",
                            "suggested_type": "entity",
                        },
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--queue",
            "split",
            "--include-split-llm",
        ],
    )

    main()

    summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    assert summary["inputs_requested"] == 1


def test_run_ai_candidate_review_cli_excludes_manual_by_default(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "queue_type": "manual",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "vault",
                            "suggested_concept_id": "C_VAULT",
                            "suggested_type": "entity",
                        }
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--queue",
            "manual",
        ],
    )

    main()

    summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    assert summary["inputs_requested"] == 0


def test_run_ai_candidate_review_cli_includes_manual_with_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "queue_type": "manual",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "vault",
                            "suggested_concept_id": "C_VAULT",
                            "suggested_type": "entity",
                        }
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--queue",
            "manual",
            "--include-manual-llm",
        ],
    )

    main()

    summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    assert summary["inputs_requested"] == 1


def test_compile_split_suggestions_cli_outputs_validated_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    split_input_path = tmp_path / "ai_split_review_inputs.json"
    output_dir = tmp_path / "split-compiled"
    split_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "split",
                    "queue_type": "split",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "REST API",
                            "suggested_concept_id": "C_REST_API",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-002",
                            "surface": "REST",
                            "suggested_concept_id": "C_REST",
                            "suggested_type": "entity",
                            "parent_candidate_id": "CC-001",
                            "candidate_relation": "subspan_of",
                            "warnings": ["subspan_candidate"],
                        },
                    ],
                    "similarities": [
                        {
                            "left_candidate_id": "CC-001",
                            "right_candidate_id": "CC-002",
                            "relation_type": "subspan_candidate",
                            "score": 0.9,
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
            "compile-split-suggestions",
            "--split-input-file",
            str(split_input_path),
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    compiled = json.loads((output_dir / "ai_split_suggestions.json").read_text(encoding="utf-8"))
    validated = json.loads(
        (output_dir / "ai_split_suggestions_validated.json").read_text(encoding="utf-8")
    )
    context_items = json.loads(
        (output_dir / "ai_context_review_items.json").read_text(encoding="utf-8")
    )
    suppressed_items = json.loads(
        (output_dir / "ai_suppressed_items.json").read_text(encoding="utf-8")
    )
    conflict_items = json.loads(
        (output_dir / "ai_product_conflict_items.json").read_text(encoding="utf-8")
    )
    summary = json.loads(
        (output_dir / "ai_split_compile_summary.json").read_text(encoding="utf-8")
    )
    assert compiled[0]["suggestions"][0]["suggestion_type"] == "concept_split"
    assert validated[0]["status"] == "valid"
    assert context_items == []
    assert suppressed_items == []
    assert conflict_items == []
    assert summary["concept_split_suggestions"] == 1


def test_run_ai_candidate_review_cli_marks_empty_suggestions_partial(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "token",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        }
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    def _empty_generate(
        self: Any,
        prompt: str,
        *,
        review_input: AICandidateReviewInput,
        prompt_hash: str,
    ) -> AICandidateLLMRawResponse:
        del self, prompt, prompt_hash
        return AICandidateLLMRawResponse(
            backend="mock",
            model="mock-empty",
            input_id=review_input.input_id,
            group_id=review_input.group_id,
            prompt_hash="hash",
            raw_text=json.dumps({"decisions": []}, ensure_ascii=False),
            created_at="2026-04-29T00:00:00+00:00",
            status="ok",
        )

    monkeypatch.setattr(
        "semantic_dsl_lab.services.ai_candidate_llm_runner.MockAICandidateLLMBackend.generate",
        _empty_generate,
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--max-inputs",
            "1",
        ],
    )

    main()

    validated = json.loads(
        (output_dir / "ai_suggestions_validated.json").read_text(encoding="utf-8")
    )
    validation_summary = json.loads(
        (output_dir / "ai_suggestion_validation_summary.json").read_text(encoding="utf-8")
    )
    run_summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    assert validated[0]["status"] == "partial"
    assert validated[0]["invalid_items"][0]["reason_code"] == "empty_suggestions"
    assert validated[0]["invalid_items"][0]["retry_attempted"] is True
    assert validated[0]["invalid_items"][0]["recommended_action"] == "manual_review_input"
    assert validation_summary["partial_batches"] == 1
    assert validation_summary["empty_suggestion_batches"] == 1
    assert run_summary["empty_suggestion_batches"] == 1
    assert run_summary["needs_manual_review_batches"] == 1


def test_run_ai_candidate_review_cli_retries_and_recovers(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "token",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-002",
                            "surface": "トークン",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        },
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")
    call_count = {"value": 0}

    def _retry_then_recover_generate(
        self: Any,
        prompt: str,
        *,
        review_input: AICandidateReviewInput,
        prompt_hash: str,
    ) -> AICandidateLLMRawResponse:
        del self, prompt, prompt_hash
        call_count["value"] += 1
        raw_text = (
            json.dumps({"decisions": []}, ensure_ascii=False)
            if call_count["value"] == 1
            else json.dumps(
                {
                    "decisions": [
                        {
                            "suggestion_type": "concept_group",
                            "representative_candidate_id": "CC-001",
                            "merge_candidate_ids": ["CC-002"],
                            "separate_candidate_ids": [],
                            "review_notes": ["retry recovered"],
                            "confidence": 0.7,
                        }
                    ]
                },
                ensure_ascii=False,
            )
        )
        return AICandidateLLMRawResponse(
            backend="mock",
            model="mock-retry",
            input_id=review_input.input_id,
            group_id=review_input.group_id,
            prompt_hash="hash",
            raw_text=raw_text,
            created_at="2026-04-29T00:00:00+00:00",
            status="ok",
        )

    monkeypatch.setattr(
        "semantic_dsl_lab.services.ai_candidate_llm_runner.MockAICandidateLLMBackend.generate",
        _retry_then_recover_generate,
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--max-inputs",
            "1",
            "--max-retries",
            "1",
        ],
    )

    main()

    raw_responses = json.loads(
        (output_dir / "ai_llm_raw_responses.json").read_text(encoding="utf-8")
    )
    run_summary = json.loads((output_dir / "ai_llm_run_summary.json").read_text(encoding="utf-8"))
    assert call_count["value"] == 2
    assert len(raw_responses) == 2
    assert raw_responses[0]["attempt"] == 1
    assert raw_responses[1]["attempt"] == 2
    assert raw_responses[1]["retry_triggered_by"] == "empty_suggestions"
    assert run_summary["validation_valid_batches"] == 1
    assert run_summary["retries_attempted"] == 1
    assert run_summary["retry_recovered_batches"] == 1


def test_run_ai_candidate_review_cli_uses_profile_contextual_merge_blocklist(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    document_profile_path = tmp_path / "document_profile.json"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "認証資格情報",
                            "suggested_concept_id": "C_CREDENTIAL",
                            "suggested_type": "entity",
                        },
                        {
                            "candidate_id": "CC-002",
                            "surface": "コード",
                            "suggested_concept_id": "C_CODE",
                            "suggested_type": "entity",
                        },
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    document_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "doc",
                "profile_type": "document",
                "extends": "base_profile",
                "rules": [],
                "ai_candidate_review": {
                    "contextual_merge_blocklist": ["コード"],
                },
                "status": "draft",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    def _generate(
        self: Any,
        prompt: str,
        *,
        review_input: AICandidateReviewInput,
        prompt_hash: str,
    ) -> AICandidateLLMRawResponse:
        del self, prompt, prompt_hash
        return AICandidateLLMRawResponse(
            backend="mock",
            model="mock-profile",
            input_id=review_input.input_id,
            group_id=review_input.group_id,
            prompt_hash="hash",
            raw_text=json.dumps(
                {
                    "decisions": [
                        {
                            "suggestion_type": "concept_group",
                            "representative_candidate_id": "CC-001",
                            "merge_candidate_ids": ["CC-002"],
                            "separate_candidate_ids": [],
                            "review_notes": [
                                "コードは文脈として関連するが、別の概念となる可能性がある。"
                            ],
                            "confidence": 0.7,
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            created_at="2026-04-30T00:00:00+00:00",
            status="ok",
        )

    monkeypatch.setattr(
        "semantic_dsl_lab.services.ai_candidate_llm_runner.MockAICandidateLLMBackend.generate",
        _generate,
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--document-profile",
            str(document_profile_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
            "--max-inputs",
            "1",
        ],
    )

    main()

    validated = json.loads(
        (output_dir / "ai_suggestions_validated.json").read_text(encoding="utf-8")
    )
    validation_summary = json.loads(
        (output_dir / "ai_suggestion_validation_summary.json").read_text(encoding="utf-8")
    )
    suggestion = validated[0]["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert suggestion["merge_candidate_ids"] == []
    assert suggestion["separate_candidate_ids"] == ["CC-002"]
    assert suggestion["raw_review_notes"] == [
        "コードは文脈として関連するが、別の概念となる可能性がある。"
    ]
    assert "_semantic_guard_flags" not in suggestion
    assert validation_summary["context_merge_rewrites"] == 1
    assert validation_summary["raw_notes_preserved"] == 1


def test_run_ai_candidate_review_cli_works_without_base_profile_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    document_profile_path = tmp_path / "document_profile.json"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "token",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        }
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    document_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "doc",
                "profile_type": "document",
                "extends": "base_profile",
                "target_document": "docs/example.md",
                "rules": [],
                "status": "draft",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--document-profile",
            str(document_profile_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    assert (output_dir / "ai_llm_run_summary.json").exists()


def _fake_analysis_bootstrap(
    self: object,
    *,
    output_dir: Path | None = None,
    **_: object,
) -> None:
    assert output_dir is not None
    _write_bootstrap_review_files(output_dir)


def _write_bootstrap_review_files_with_review_ids(
    bootstrap_dir: Path,
    *,
    review_ids: tuple[str, str],
) -> None:
    _write_bootstrap_review_files(bootstrap_dir)
    review_items = json.loads(
        (bootstrap_dir / "bootstrap_review_items.json").read_text(encoding="utf-8")
    )
    review_items[0]["review_id"] = review_ids[0]
    review_items[1]["review_id"] = review_ids[1]
    (bootstrap_dir / "bootstrap_review_items.json").write_text(
        json.dumps(review_items, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _write_group_review_bootstrap_files(bootstrap_dir: Path) -> None:
    _write_bootstrap_review_files(bootstrap_dir)
    review_items = json.loads(
        (bootstrap_dir / "bootstrap_review_items.json").read_text(encoding="utf-8")
    )
    for review_item in review_items:
        review_item["similarity_group_ids"] = ["CSG-001"]
    (bootstrap_dir / "bootstrap_review_items.json").write_text(
        json.dumps(review_items, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _write_pending_filter_bootstrap_files(bootstrap_dir: Path) -> None:
    bootstrap_dir.mkdir(parents=True, exist_ok=True)
    (bootstrap_dir / "concept_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "token",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "evidence": ["AF-001:token"],
                },
                {
                    "candidate_id": "CC-002",
                    "surface": "トークン",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "evidence": ["AF-002:トークン"],
                },
                {
                    "candidate_id": "CC-003",
                    "surface": "secret",
                    "suggested_concept_id": "C_SECRET",
                    "suggested_type": "entity",
                    "evidence": ["AF-003:secret"],
                    "warnings": [
                        {
                            "warning_id": "W-003",
                            "candidate_id": "CC-003",
                            "fragment_id": "AF-003",
                            "warning_label": "generic_warning",
                            "message": "manual confirmation required",
                        }
                    ],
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
                    "similarity_group_ids": ["CSG-001"],
                },
                {
                    "review_id": "BR-002",
                    "candidate_type": "concept",
                    "candidate_id": "CC-002",
                    "source_text": "トークン",
                    "suggestion": "トークン -> C_TOKEN",
                    "similarity_group_ids": ["CSG-001"],
                },
                {
                    "review_id": "BR-003",
                    "candidate_type": "concept",
                    "candidate_id": "CC-003",
                    "source_text": "secret",
                    "suggestion": "secret -> C_SECRET",
                    "warnings": [
                        {
                            "warning_id": "W-003",
                            "candidate_id": "CC-003",
                            "fragment_id": "AF-003",
                            "warning_label": "generic_warning",
                            "message": "manual confirmation required",
                        }
                    ],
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


def _write_bootstrap_review_files_with_shifted_candidate_ids(bootstrap_dir: Path) -> None:
    bootstrap_dir.mkdir(parents=True, exist_ok=True)
    (bootstrap_dir / "concept_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "new",
                    "local_concept_id": "DOC_CONCEPT:NEW",
                    "suggested_concept_id": "C_NEW",
                    "suggested_type": "entity",
                    "evidence": ["AF-000:new"],
                },
                {
                    "candidate_id": "CC-002",
                    "surface": "token",
                    "local_concept_id": "DOC_CONCEPT:TOKEN",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "evidence": ["AF-001:token"],
                },
                {
                    "candidate_id": "CC-003",
                    "surface": "トークン",
                    "local_concept_id": "DOC_CONCEPT:JA_TOKEN",
                    "suggested_concept_id": "C_TOKEN_JA",
                    "suggested_type": "entity",
                    "evidence": ["AF-002:トークン"],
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
                    "review_id": "BR-101",
                    "candidate_type": "concept",
                    "candidate_id": "CC-001",
                    "source_text": "new",
                    "suggestion": "new -> C_NEW",
                },
                {
                    "review_id": "BR-102",
                    "candidate_type": "concept",
                    "candidate_id": "CC-002",
                    "source_text": "token",
                    "suggestion": "token -> C_TOKEN",
                },
                {
                    "review_id": "BR-103",
                    "candidate_type": "concept",
                    "candidate_id": "CC-003",
                    "source_text": "トークン",
                    "suggestion": "トークン -> C_TOKEN_JA",
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "candidate_similarities.json").write_text("[]", encoding="utf-8")
    (bootstrap_dir / "candidate_similarity_groups.json").write_text("[]", encoding="utf-8")


def test_analysis_session_cli_creates_session_files(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("# Login\n\ntoken を保護してください。\n", encoding="utf-8")
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        _fake_analysis_bootstrap,
    )
    inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )

    main()

    session_dirs = sorted(sessions_root.iterdir())
    assert len(session_dirs) == 1
    session_dir = session_dirs[0]
    assert (session_dir / "session.json").exists()
    assert (session_dir / "decisions.json").exists()
    assert (session_dir / "history.log").exists()
    assert (session_dir / "artifacts" / "bootstrap" / "bootstrap_review_items.json").exists()
    session_data = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
    bundle = session_data["config"]["resource_bundle"]
    input_overrides = session_data["config"]["input_overrides"]
    assert bundle["profile_stack"]["base_profile_path"].endswith("base_profile.json")
    assert bundle["normalization_dir"] == "shared_resources/normalization"
    assert input_overrides["base_profile_path"] is None
    assert input_overrides["overlay_profile_paths"] is None
    assert input_overrides["concepts_path"] is None
    assert input_overrides["results_path"] is None
    assert input_overrides["templates_path"] is None
    assert input_overrides["normalization_dir"] is None
    captured = capsys.readouterr().out
    assert "=== ANALYSIS SESSION STARTUP ===" in captured
    assert "MESSAGE: Created session" in captured


def test_analysis_session_cli_uses_session_label_in_directory_name(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "requirements-specification.md"
    source_path.write_text("# Requirements\n\nAST を管理する。\n", encoding="utf-8")
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        _fake_analysis_bootstrap,
    )
    inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
            "--session-label",
            "managed-requirements",
        ],
    )

    main()

    session_dir = next(sessions_root.iterdir())
    assert "managed-requirements-requirements-specification" in session_dir.name


def test_extract_cli_honors_concept_registry_argument(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    registry_path = tmp_path / "concept_registry.json"
    registry_path.write_text('{"concepts": [], "aliases": []}', encoding="utf-8")
    captured: dict[str, Path | None] = {"path": None}

    def fake_extract(self: object, **kwargs: object) -> ExtractionResult:
        captured["path"] = kwargs.get("concept_registry_path")  # type: ignore[assignment]
        return ExtractionResult()

    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.main.ExtractionPipeline.extract",
        fake_extract,
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "extract",
            "token を保護してください。",
            "--concept-registry",
            str(registry_path),
        ],
    )

    main()

    assert captured["path"] == registry_path


def test_analysis_session_rebuild_uses_cli_normalization_override_for_existing_session(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token を保護してください。\n", encoding="utf-8")
    override_normalization_dir = tmp_path / "custom-normalization"
    override_normalization_dir.mkdir()
    captured_normalization_dirs: list[str] = []

    def fake_bootstrap(
        self: object,
        *,
        output_dir: Path | None = None,
        resource_bundle: Any | None = None,
        **_: object,
    ) -> None:
        assert output_dir is not None
        assert resource_bundle is not None
        captured_normalization_dirs.append(resource_bundle.normalization_dir)
        _write_bootstrap_review_files(output_dir)

    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        fake_bootstrap,
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    main()

    rebuild_inputs = iter(["1", "u", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(rebuild_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
            "--normalization-dir",
            str(override_normalization_dir),
        ],
    )
    with pytest.raises(SystemExit):
        main()

    assert captured_normalization_dirs[0].endswith("/shared_resources/normalization")
    assert captured_normalization_dirs[1] == str(override_normalization_dir.resolve())


def test_analysis_session_rebuild_uses_absolute_concept_seed_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token を保護してください。\n", encoding="utf-8")
    seed_path = tmp_path / "seed.json"
    seed_path.write_text("[]", encoding="utf-8")
    other_cwd = tmp_path / "elsewhere"
    other_cwd.mkdir()
    captured_seed_paths: list[str | None] = []

    def fake_bootstrap(
        self: object,
        *,
        output_dir: Path | None = None,
        concept_seed_path: Path | None = None,
        **_: object,
    ) -> None:
        assert output_dir is not None
        captured_seed_paths.append(None if concept_seed_path is None else str(concept_seed_path))
        _write_bootstrap_review_files(output_dir)

    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        fake_bootstrap,
    )
    monkeypatch.chdir(tmp_path)
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
            "--concept-seed",
            seed_path.name,
        ],
    )
    main()

    monkeypatch.chdir(other_cwd)
    rebuild_inputs = iter(["1", "u", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(rebuild_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    with pytest.raises(SystemExit):
        main()

    assert captured_seed_paths == [str(seed_path.resolve()), str(seed_path.resolve())]


def test_analysis_session_rebuild_preserves_concept_registry_roundtrip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token を保護してください。\n", encoding="utf-8")
    registry_path = tmp_path / "concept_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "registry_id": "test_registry",
                "version": "2026-05-10",
                "concepts": [],
                "relations": [],
                "merge_blocks": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    captured_registry_paths: list[str | None] = []

    def fake_bootstrap(
        self: object,
        *,
        output_dir: Path | None = None,
        resource_bundle: Any | None = None,
        **_: object,
    ) -> None:
        assert output_dir is not None
        assert resource_bundle is not None
        captured_registry_paths.append(resource_bundle.materialized_registry_view_path)
        _write_bootstrap_review_files(output_dir)

    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        fake_bootstrap,
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
            "--concept-registry",
            str(registry_path),
        ],
    )
    main()

    rebuild_inputs = iter(["1", "u", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(rebuild_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    with pytest.raises(SystemExit):
        main()

    assert captured_registry_paths == [str(registry_path.resolve()), str(registry_path.resolve())]


def test_analysis_session_cli_resume_persists_decision(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token を保護してください。\n", encoding="utf-8")
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        _fake_analysis_bootstrap,
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    main()

    review_inputs = iter(["1", "r", "a", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(review_inputs))
    with pytest.raises(SystemExit):
        main()

    session_dir = next(sessions_root.iterdir())
    decisions = json.loads((session_dir / "decisions.json").read_text(encoding="utf-8"))
    assert decisions["decisions"][0]["status"] == "approved"
    captured = capsys.readouterr().out
    assert "=== SINGLE CANDIDATE REVIEW ===" in captured
    assert "FIELD candidate_id: CC-001" in captured
    assert "FIELD queue_type: single_review" in captured
    assert "FIELD queue_reason_labels: manual_review_fallback" in captured
    assert (
        "FIELD queue_reason_summary: single_review because no similarity group "
        "or explicit warning trigger was found"
    ) in captured
    assert "FIELD source_text_preview_split:" in captured


def test_analysis_session_cli_creates_sessions_from_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sessions_root = tmp_path / "sessions"
    source_dir = tmp_path / "docs"
    source_dir.mkdir()
    (source_dir / "a.md").write_text("alpha\n", encoding="utf-8")
    (source_dir / "b.txt").write_text("beta\n", encoding="utf-8")
    (source_dir / "ignore.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        _fake_analysis_bootstrap,
    )
    inputs = iter(["n", str(source_dir), "a", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )

    main()

    assert len(sorted(sessions_root.iterdir())) == 2


def test_analysis_session_group_review_marks_group_candidates_done(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token\nトークン\n", encoding="utf-8")
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        lambda self, *, output_dir=None, **_: _write_group_review_bootstrap_files(output_dir),
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    main()

    review_inputs = iter(["1", "r", "m", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(review_inputs))
    with pytest.raises(SystemExit):
        main()

    session_dir = next(sessions_root.iterdir())
    decisions = json.loads((session_dir / "decisions.json").read_text(encoding="utf-8"))
    decision_candidates = {item["candidate_id"] for item in decisions["decisions"]}
    assert {"CC-001", "CC-002"} <= decision_candidates
    captured = capsys.readouterr().out
    assert "FIELD queue_type: group_review" in captured
    assert "FIELD queue_reason_labels: similarity_group, alias_candidate" in captured
    assert (
        "FIELD queue_reason_summary: group_review because candidate belongs to "
        "alias_candidate group CSG-001"
    ) in captured
    assert "FIELD queue_evidence: group_id:CSG-001" in captured


def test_analysis_session_inspect_can_transition_to_review_action(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token を保護してください。\n", encoding="utf-8")
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        _fake_analysis_bootstrap,
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    main()

    inspect_inputs = iter(["1", "i", "c", "1", "a", "a", "b", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(inspect_inputs))
    with pytest.raises(SystemExit):
        main()

    session_dir = next(sessions_root.iterdir())
    decisions = json.loads((session_dir / "decisions.json").read_text(encoding="utf-8"))
    assert decisions["decisions"][0]["review_id"] == "BR-001"
    assert decisions["decisions"][0]["status"] == "approved"
    captured = capsys.readouterr().out
    assert "=== INSPECT CANDIDATE ===" in captured
    assert "COMMAND inspect-candidate:" in captured
    assert "ACTIONS: a=act / b=back / q=quit" in captured
    assert "=== SINGLE CANDIDATE REVIEW ===" in captured


def test_analysis_session_pending_list_filters(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token\nトークン\nsecret\n", encoding="utf-8")
    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        lambda self, *, output_dir=None, **_: _write_pending_filter_bootstrap_files(output_dir),
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    main()

    inspect_inputs = iter(
        [
            "1",
            "i",
            "f",
            "group_review",
            "",
            "",
            "l",
            "f",
            "",
            "generic_warning",
            "",
            "l",
            "f",
            "",
            "",
            "secret",
            "l",
            "x",
            "l",
            "q",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(inspect_inputs))
    with pytest.raises(SystemExit):
        main()

    sections = capsys.readouterr().out.split("=== PENDING REVIEWS ===")
    assert len(sections) >= 5
    group_section = sections[1]
    warning_section = sections[2]
    surface_section = sections[3]
    cleared_section = sections[4]

    assert "FIELD active_filter: queue_type=group_review" in group_section
    assert "candidate_id=CC-001 | surface=token | queue_type=group_review" in group_section
    assert "candidate_id=CC-002 | surface=トークン | queue_type=group_review" in group_section
    assert "candidate_id=CC-003" not in group_section
    assert "FIELD matched_pending_items: 2" in group_section

    assert "FIELD active_filter: warning_label=generic_warning" in warning_section
    assert "candidate_id=CC-003 | surface=secret | queue_type=single_review" in warning_section
    assert "candidate_id=CC-001" not in warning_section
    assert "FIELD matched_pending_items: 1" in warning_section

    assert "FIELD active_filter: surface~=secret" in surface_section
    assert "candidate_id=CC-003 | surface=secret | queue_type=single_review" in surface_section
    assert "candidate_id=CC-002" not in surface_section
    assert "FIELD matched_pending_items: 1" in surface_section

    assert "FIELD active_filter: -" in cleared_section
    assert "candidate_id=CC-001 | surface=token | queue_type=group_review" in cleared_section
    assert "candidate_id=CC-002 | surface=トークン | queue_type=group_review" in cleared_section
    assert "candidate_id=CC-003 | surface=secret | queue_type=single_review" in cleared_section
    assert "FIELD matched_pending_items: 3" in cleared_section


def test_analysis_session_rebuild_matches_decisions_by_candidate_id(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token\nトークン\n", encoding="utf-8")
    review_id_sets = iter([("BR-001", "BR-002"), ("BR-101", "BR-102")])

    def fake_bootstrap_with_changed_review_ids(
        self: object,
        *,
        output_dir: Path | None = None,
        **_: object,
    ) -> None:
        assert output_dir is not None
        _write_bootstrap_review_files_with_review_ids(
            output_dir,
            review_ids=next(review_id_sets),
        )

    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        fake_bootstrap_with_changed_review_ids,
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    main()

    review_inputs = iter(["1", "r", "a", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(review_inputs))
    with pytest.raises(SystemExit):
        main()

    session_dir = next(sessions_root.iterdir())
    session_data = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
    assert session_data["completed_review_items"] == 1

    rebuild_inputs = iter(["1", "u", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(rebuild_inputs))
    with pytest.raises(SystemExit):
        main()

    rebuilt_session = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
    assert rebuilt_session["completed_review_items"] == 1
    decisions = json.loads((session_dir / "decisions.json").read_text(encoding="utf-8"))
    assert decisions["decisions"][0]["candidate_id"] == "CC-001"


def test_analysis_session_rebuild_matches_decisions_by_local_concept_id_when_candidate_ids_shift(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.md"
    source_path.write_text("token\nトークン\n", encoding="utf-8")
    bootstrap_round = iter([1, 2])

    def fake_bootstrap_with_shift(
        self: object,
        *,
        output_dir: Path | None = None,
        **_: object,
    ) -> None:
        assert output_dir is not None
        round_no = next(bootstrap_round)
        if round_no == 1:
            _write_bootstrap_review_files(output_dir)
            candidates = json.loads(
                (output_dir / "concept_candidates.json").read_text(encoding="utf-8")
            )
            candidates[0]["local_concept_id"] = "DOC_CONCEPT:TOKEN"
            candidates[1]["local_concept_id"] = "DOC_CONCEPT:JA_TOKEN"
            (output_dir / "concept_candidates.json").write_text(
                json.dumps(candidates, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        else:
            _write_bootstrap_review_files_with_shifted_candidate_ids(output_dir)

    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.analysis_session_commands."
        "ResourceBootstrapPipeline.bootstrap",
        fake_bootstrap_with_shift,
    )
    create_inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(create_inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )
    main()

    review_inputs = iter(["1", "r", "a", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(review_inputs))
    with pytest.raises(SystemExit):
        main()

    session_dir = next(sessions_root.iterdir())

    rebuild_inputs = iter(["1", "u", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(rebuild_inputs))
    with pytest.raises(SystemExit):
        main()

    rebuilt_session = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
    assert rebuilt_session["completed_review_items"] == 1

    review_items = json.loads(
        (
            session_dir / "artifacts" / "bootstrap" / "bootstrap_review_items.json"
        ).read_text(encoding="utf-8")
    )
    assert review_items[1]["candidate_id"] == "CC-002"

    decisions = json.loads((session_dir / "decisions.json").read_text(encoding="utf-8"))
    assert decisions["decisions"][0]["local_concept_id"] == "DOC_CONCEPT:TOKEN"
    assert decisions["decisions"][0]["decision_key"] == "DOC_CONCEPT:TOKEN"


def test_analysis_session_rejects_docx_source(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sessions_root = tmp_path / "sessions"
    source_path = tmp_path / "spec.docx"
    source_path.write_bytes(b"fake-docx")
    inputs = iter(["n", str(source_path), "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "analysis-session",
            "--sessions-root",
            str(sessions_root),
        ],
    )

    main()

    assert not sessions_root.exists() or not any(sessions_root.iterdir())
    captured = capsys.readouterr().out
    assert "Supported session files are .md and .txt." in captured


def test_run_ai_candidate_review_cli_uses_explicit_base_profile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_input_path = tmp_path / "ai_review_inputs.json"
    prompt_path = tmp_path / "prompt.md"
    base_profile_path = tmp_path / "base_profile.json"
    document_profile_path = tmp_path / "document_profile.json"
    output_dir = tmp_path / "ai-review-run"
    review_input_path.write_text(
        json.dumps(
            [
                {
                    "input_id": "AIRI-001",
                    "group_id": "CSG-001",
                    "task": "task",
                    "candidates": [
                        {
                            "candidate_id": "CC-001",
                            "surface": "token",
                            "suggested_concept_id": "C_TOKEN",
                            "suggested_type": "entity",
                        }
                    ],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    base_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "custom_base",
                "profile_type": "base",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    document_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "doc",
                "profile_type": "document",
                "extends": "custom_base",
                "target_document": "docs/example.md",
                "rules": [],
                "status": "draft",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    prompt_path.write_text("Prompt\n\n{{INPUT_JSON}}", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "run-ai-candidate-review",
            "--review-input-file",
            str(review_input_path),
            "--base-profile",
            str(base_profile_path),
            "--document-profile",
            str(document_profile_path),
            "--prompt-file",
            str(prompt_path),
            "--backend",
            "mock",
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    assert (output_dir / "ai_llm_run_summary.json").exists()
