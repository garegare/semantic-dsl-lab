from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.document_validation_service import DocumentValidationService


def test_document_validation_reports_missing_heading_context_for_plain_paragraph() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
    )

    reports = DocumentValidationService().validate(parse_result)

    assert len(reports) == 1
    assert reports[0].block_type == "paragraph"
    assert reports[0].warning_issues == ["missing_heading_context"]
