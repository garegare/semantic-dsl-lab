from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


def test_pipeline_extracts_login_rule() -> None:
    expected_dsl = (
        "WHEN(COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5), "
        "SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT))"
    )
    pipeline = ExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
    )
    assert len(result.rules) == 1
    assert result.document_parse_result is not None
    assert result.document_blocks[0].block_type == "paragraph"
    warning_labels = [
        issue.error_label
        for issue in result.document_block_validation_reports[0].warning_issues
    ]
    assert warning_labels == ["missing_heading_context"]
    assert result.rules[0].dsl == expected_dsl
    assert result.review_items[0].generated_text.startswith("ログインが5回連続で失敗した場合")
    assert result.review_items[0].template_match_summary.selected_template_id == "T001"
    assert result.review_items[0].template_match_summary.selected_summary.startswith("T001 を採用")
    assert any(
        candidate.template_id == "T001" and candidate.status == "selected"
        for candidate in result.review_items[0].template_match_summary.candidates
    )
    assert any(
        binding.startswith("count=5")
        for binding in result.review_items[0].template_match_summary.binding_summaries
    )
    assert "AF-001" in result.parse_traces[0].fragment_ids
    assert "F-001" in result.parse_traces[0].fragment_ids
    assert "B-001" in result.parse_traces[0].block_ids
    assert any(
        line
        == (
            "fragment_split:F-001:rule=BP-002:effect=split_after_condition_clause:"
            "boundary=16:priority=40:confidence=0.90"
        )
        for line in result.parse_traces[0].decision_log
    )
    assert result.fragment_validation_reports[0].analysis_fragment_id == "AF-001"
    assert result.fragment_validation_reports[0].sufficient_for_ast is True
    assert result.review_items[0].heading_path == []
    assert result.review_items[0].block_type == "paragraph"


def test_pipeline_exposes_fragment_validation_for_exception_clause() -> None:
    pipeline = ExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ただし管理者アカウントはロック対象外とする。",
    )

    assert result.fragment_validation_reports[0].sufficient_for_ast is True
    assert "needs_previous_rule" in [
        issue.error_label for issue in result.fragment_validation_reports[0].needs_context
    ]
    assert result.fragment_validation_reports[0].blocking_issues == []
    assert "context dependency detected" in [
        issue.error_label for issue in result.fragment_validation_reports[0].warning_issues
    ]
    assert any(
        line == "fragment_validation:AF-001:needs_context=needs_previous_rule"
        for line in result.parse_traces[0].decision_log
    )
    assert any(
        line == "fragment_validation:AF-001:warning_issue=context dependency detected"
        for line in result.parse_traces[0].decision_log
    )
    assert any(
        line == "fragment_validation:AF-001:warning_issue=unresolved_exception_scope"
        for line in result.parse_traces[0].decision_log
    )


def test_pipeline_populates_review_and_fallback_queues() -> None:
    pipeline = ExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ただし管理者アカウントはロック対象外とする。不明な文です。",
    )

    assert any(item.queue_type == "review" for item in result.review_queue)
    assert any(item.queue_type == "fallback" for item in result.fallback_queue)
    assert any(item.review_id is not None for item in result.review_queue)
    assert any("ast_build_failed" in item.reasons for item in result.fallback_queue)
