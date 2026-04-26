from semantic_dsl_lab.models.review import ReviewItem
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.services.profile_improvement_service import ProfileImprovementService


def test_pipeline_collects_profile_improvement_candidates() -> None:
    pipeline = ExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ただし管理者アカウントはロック対象外とする。同様とする。",
    )

    assert result.profile_improvement_candidates
    assert any(
        candidate.kind == "add_context_rule"
        for candidate in result.profile_improvement_candidates
    )
    assert any(
        "AF-001" in candidate.source_fragment_ids
        for candidate in result.profile_improvement_candidates
    )


def test_profile_improvement_collects_review_feedback_candidates() -> None:
    candidates = ProfileImprovementService().collect(
        reports=[],
        review_items=[
            ReviewItem(
                review_id="REV-R-001",
                rule_id="R-001",
                analysis_fragment_id="AF-009",
                source_text="注意事項",
                block_type="note",
                generated_text="注意事項",
                confidence=0.5,
                fragment_validation_summary=["ambiguous_note_scope"],
                reviewer_note="note の適用範囲を section に結びたい",
            )
        ],
    )

    assert any(candidate.kind == "refine_note_rule" for candidate in candidates)
    assert any(candidate.kind == "review_feedback" for candidate in candidates)
    assert any("AF-009" in candidate.source_fragment_ids for candidate in candidates)
