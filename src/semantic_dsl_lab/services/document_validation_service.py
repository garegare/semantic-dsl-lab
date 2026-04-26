from semantic_dsl_lab.models.document_block import (
    DocumentBlockValidationReport,
    DocumentParseResult,
)
from semantic_dsl_lab.models.validation_issue import ValidationIssue


class DocumentValidationService:
    """DocumentBlock 構造の最低限の整合性を検証する service。"""

    def validate(self, parse_result: DocumentParseResult) -> list[DocumentBlockValidationReport]:
        """heading_path と親子関係の欠落を block 単位で検証する。"""
        reports: list[DocumentBlockValidationReport] = []
        blocks_by_id = {block.block_id: block for block in parse_result.blocks}

        for block in parse_result.blocks:
            issues: list[ValidationIssue] = []
            warning_issues: list[ValidationIssue] = []

            if block.block_type in {"paragraph", "list_item"} and not block.text.strip():
                issues.append(
                    ValidationIssue(
                        error_label="empty_text_block",
                        severity="blocking",
                    )
                )

            if (
                block.block_type == "list_item"
                and block.depth > 0
                and block.parent_block_id is None
            ):
                issues.append(
                    ValidationIssue(
                        error_label="missing_list_parent_context",
                        severity="blocking",
                    )
                )

            if block.parent_block_id is not None and block.parent_block_id not in blocks_by_id:
                issues.append(
                    ValidationIssue(
                        error_label="missing_parent_block",
                        severity="blocking",
                    )
                )

            if (
                block.block_type == "table"
                and block.metadata.get("has_header", "false") != "true"
            ):
                warning_issues.append(
                    ValidationIssue(
                        error_label="missing_table_header_context",
                        severity="warning",
                    )
                )

            if (
                block.block_type == "table_row"
                and block.parent_block_id is None
            ):
                issues.append(
                    ValidationIssue(
                        error_label="missing_parent_block",
                        severity="blocking",
                    )
                )

            if (
                block.block_type == "table_cell"
                and block.parent_block_id is None
            ):
                issues.append(
                    ValidationIssue(
                        error_label="missing_parent_block",
                        severity="blocking",
                    )
                )

            if (
                block.block_type == "table_cell"
                and block.metadata.get("cell_role") == "body"
                and block.metadata.get("table_block_id") in blocks_by_id
            ):
                table_block = blocks_by_id[block.metadata["table_block_id"]]
                if table_block.metadata.get("has_header", "false") != "true":
                    warning_issues.append(
                        ValidationIssue(
                            error_label="missing_table_header_context",
                            severity="warning",
                        )
                    )

            if block.block_type in {"paragraph", "list_item"} and block.heading_path == []:
                warning_issues.append(
                    ValidationIssue(
                        error_label="missing_heading_context",
                        severity="warning",
                    )
                )

            reports.append(
                DocumentBlockValidationReport(
                    block_id=block.block_id,
                    block_type=block.block_type,
                    heading_path=block.heading_path,
                    issues=issues,
                    warning_issues=warning_issues,
                )
            )

        return reports
