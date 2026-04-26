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
    assert [issue.error_label for issue in reports[0].warning_issues] == [
        "missing_heading_context"
    ]


def test_document_validation_reports_missing_table_header_context() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text="| 項目 | 値 |\n| 失敗回数 | 5 |\n",
    )

    reports = DocumentValidationService().validate(parse_result)

    table_reports = [report for report in reports if report.block_type == "table"]
    cell_reports = [report for report in reports if report.block_type == "table_cell"]

    assert len(table_reports) == 1
    assert [issue.error_label for issue in table_reports[0].warning_issues] == [
        "missing_table_header_context"
    ]
    assert all(
        [issue.error_label for issue in report.warning_issues]
        == ["missing_table_header_context"]
        for report in cell_reports
    )
