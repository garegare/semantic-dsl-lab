from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


def test_pipeline_extracts_login_rule() -> None:
    pipeline = ExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
    )
    assert len(result.rules) == 1
    assert result.rules[0].dsl == "WHEN(COUNT(CONSECUTIVE(EVENT(C_LOGIN, RESULT_FAILURE)), 5), SHALL(C_SYSTEM, C_LOCK, C_ACCOUNT))"
    assert result.review_items[0].generated_text.startswith("ログインが5回連続で失敗した場合")
