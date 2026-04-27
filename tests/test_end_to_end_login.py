from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


def test_pipeline_extracts_sample_rules() -> None:
    pipeline = ExtractionPipeline()
    source_text = (
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
        "ただし管理者アカウントはロック対象外とする。"
        "ロックされたアカウントは、管理者がロック解除できる。"
        "ログインに成功した場合、システムは最終ログイン日時を更新する。"
    )
    result = pipeline.extract(source_ref="S", source_text=source_text)
    assert [rule.rule_id for rule in result.rules] == ["R-001", "R-002", "R-003", "R-004"]
    assert result.rules[1].dsl == "EXCEPT(TARGET(C_ADMIN_ACCOUNT))"
    assert any(
        link.from_id == "R-002"
        and link.to_id == "R-001"
        and link.to_type == "rule"
        and link.role == "exception_of"
        for link in result.links
    )
    assert result.rules[3].generated_text.endswith("更新しなければならない。")
