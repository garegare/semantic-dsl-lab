import json
from pathlib import Path
from typing import Literal

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateReviewInput,
    AICandidateSuggestion,
    AICandidateSuggestionBatch,
)
from semantic_dsl_lab.services.ai_candidate_review_eval_service import (
    AICandidateReviewEvalService,
    build_ai_candidate_review_evaluation_summary,
)


def _review_input(input_id: str, surfaces: list[str]) -> AICandidateReviewInput:
    return AICandidateReviewInput(
        input_id=input_id,
        group_id=f"G-{input_id}",
        task="review",
        queue_type="split",
        candidates=[
            AICandidateInputCandidate(candidate_id=f"{input_id}-{index}", surface=surface)
            for index, surface in enumerate(surfaces, start=1)
        ],
    )


def _suggestion(
    suggestion_type: Literal[
        "concept_group",
        "concept_alias",
        "concept_split",
        "concept_reject",
        "needs_human_review",
    ],
    *,
    source_candidate_ids: list[str],
    separate_candidate_ids: list[str] | None = None,
) -> AICandidateSuggestion:
    return AICandidateSuggestion(
        suggestion_id="S-001",
        suggestion_type=suggestion_type,
        representative_concept_id="C-001",
        canonical_name="canonical",
        type="entity",
        source_candidate_ids=source_candidate_ids,
        separate_candidate_ids=separate_candidate_ids or [],
        confidence=0.8,
    )


def test_build_evaluation_summary_counts_usable_batches() -> None:
    review_inputs = [
        _review_input("AIRI-001", ["REST API", "REST"]),
        _review_input("AIRI-002", ["personal access token", "token"]),
        _review_input("AIRI-003", ["Azure Key Vault", "HashiCorp Vault"]),
    ]
    validated_batches = [
        AICandidateSuggestionBatch(
            batch_id="B-001",
            input_id="AIRI-001",
            status="valid",
            suggestions=[
                _suggestion(
                    "concept_split",
                    source_candidate_ids=["AIRI-001-1", "AIRI-001-2"],
                    separate_candidate_ids=["AIRI-001-2"],
                )
            ],
        ),
        AICandidateSuggestionBatch(
            batch_id="B-002",
            input_id="AIRI-002",
            status="valid",
            suggestions=[
                _suggestion(
                    "needs_human_review",
                    source_candidate_ids=["AIRI-002-1", "AIRI-002-2"],
                    separate_candidate_ids=["AIRI-002-2"],
                )
            ],
        ),
        AICandidateSuggestionBatch(
            batch_id="B-003",
            input_id="AIRI-003",
            status="valid",
            suggestions=[
                _suggestion(
                    "concept_group",
                    source_candidate_ids=["AIRI-003-1"],
                )
            ],
        ),
    ]

    summary = build_ai_candidate_review_evaluation_summary(
        review_inputs=review_inputs,
        validated_batches=validated_batches,
        queue="split",
        backend="ollama",
        model="qwen3.5:4b",
        source_path=Path("/tmp/source.md"),
        output_dir=Path("/tmp/out"),
        review_summary={},
        run_summary={},
    )

    assert summary["usable_batches"] == 2
    assert summary["manual_needed_batches"] == 1
    assert summary["usable_rate"] == 2 / 3


def test_eval_service_writes_reproducible_outputs_with_mock_backend(tmp_path: Path) -> None:
    source_path = tmp_path / "source.md"
    source_path.write_text(
        "personal access token を保護し、token を共有しないでください。",
        encoding="utf-8",
    )
    output_dir = tmp_path / "eval"

    summary = AICandidateReviewEvalService().run(
        source_path=source_path,
        output_dir=output_dir,
        backend_name="mock",
        queue="all",
    )

    assert (output_dir / "bootstrap" / "concept_candidates.json").exists()
    assert (output_dir / "review" / "ai_review_queue_summary.json").exists()
    assert (output_dir / "run" / "ai_suggestions_validated.json").exists()
    written_summary = json.loads(
        (output_dir / "evaluation_summary.json").read_text(encoding="utf-8")
    )
    assert written_summary["backend"] == "mock"
    assert written_summary["queue"] == "all"
    assert summary["validated_batches"] == written_summary["validated_batches"]
