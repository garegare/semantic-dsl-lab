from semantic_dsl_lab.models.document_block import (
    DocumentBlockValidationReport,
    DocumentParseResult,
)


class DocumentValidationService:
    """DocumentBlock 構造の最低限の整合性を検証する service。"""

    def validate(self, parse_result: DocumentParseResult) -> list[DocumentBlockValidationReport]:
        """heading_path と親子関係の欠落を block 単位で検証する。"""
        reports: list[DocumentBlockValidationReport] = []
        blocks_by_id = {block.block_id: block for block in parse_result.blocks}

        for block in parse_result.blocks:
            issues: list[str] = []
            warning_issues: list[str] = []

            if block.block_type in {"paragraph", "list_item"} and not block.text.strip():
                issues.append("empty_text_block")

            if (
                block.block_type == "list_item"
                and block.depth > 0
                and block.parent_block_id is None
            ):
                issues.append("missing_list_parent_context")

            if block.parent_block_id is not None and block.parent_block_id not in blocks_by_id:
                issues.append("missing_parent_block")

            if block.block_type in {"paragraph", "list_item"} and block.heading_path == []:
                warning_issues.append("missing_heading_context")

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
