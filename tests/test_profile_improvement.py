from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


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
