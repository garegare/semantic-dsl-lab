from pydantic import BaseModel, Field

from semantic_dsl_lab.models.validation import ValidationCase, ValidationSet
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


class ValidationIssue(BaseModel):
    """validation 実行時に見つかった差分。"""

    case_id: str
    check: str
    expected: str
    actual: str


class ValidationReport(BaseModel):
    """validation set 実行結果の要約。"""

    validation_set_id: str
    passed: bool = True
    issues: list[ValidationIssue] = Field(default_factory=list)


class ValidationService:
    """ValidationSet を pipeline に流して回帰確認する service。"""

    def __init__(self, pipeline: ExtractionPipeline | None = None) -> None:
        """pipeline 差し替えを許しつつ validation 実行器を作る。"""
        self.pipeline = pipeline or ExtractionPipeline()

    @staticmethod
    def _append_issue(
        issues: list[ValidationIssue],
        case: ValidationCase,
        check: str,
        expected: str,
        actual: str,
    ) -> None:
        """差分が見つかった項目を report 用に積む。"""
        issues.append(
            ValidationIssue(
                case_id=case.case_id,
                check=check,
                expected=expected,
                actual=actual,
            )
        )

    def run(self, validation_set: ValidationSet) -> ValidationReport:
        """validation set 全体を実行して差分を返す。"""
        issues: list[ValidationIssue] = []

        for case in validation_set.cases:
            result = self.pipeline.extract(
                source_ref=case.case_id,
                source_text=case.source_text,
            )
            if case.expected_blocks:
                actual_blocks = [
                    {
                        "block_type": block.block_type,
                        "text": block.text,
                        "depth": block.depth,
                        "heading_path": block.heading_path,
                    }
                    for block in result.document_blocks
                ]
                expected_blocks = [
                    {
                        "block_type": block.block_type,
                        "text": block.text,
                        "depth": block.depth,
                        "heading_path": block.heading_path,
                    }
                    for block in case.expected_blocks
                ]
                if actual_blocks != expected_blocks:
                    self._append_issue(
                        issues,
                        case,
                        "expected_blocks",
                        str(expected_blocks),
                        str(actual_blocks),
                    )

            actual_fragments = [fragment.text for fragment in result.raw_fragments]
            if case.expected_fragments and actual_fragments != case.expected_fragments:
                self._append_issue(
                    issues,
                    case,
                    "expected_fragments",
                    " | ".join(case.expected_fragments),
                    " | ".join(actual_fragments),
                )

            validation_report = (
                result.fragment_validation_reports[0]
                if result.fragment_validation_reports
                else None
            )
            if case.expected_needs_context:
                actual_needs_context = (
                    [issue.error_label for issue in validation_report.needs_context]
                    if validation_report is not None
                    else []
                )
                if actual_needs_context != case.expected_needs_context:
                    self._append_issue(
                        issues,
                        case,
                        "expected_needs_context",
                        " | ".join(case.expected_needs_context),
                        " | ".join(actual_needs_context),
                    )

            if case.expected_blocking_issues:
                actual_blocking_issues = (
                    [issue.error_label for issue in validation_report.blocking_issues]
                    if validation_report is not None
                    else []
                )
                if actual_blocking_issues != case.expected_blocking_issues:
                    self._append_issue(
                        issues,
                        case,
                        "expected_blocking_issues",
                        " | ".join(case.expected_blocking_issues),
                        " | ".join(actual_blocking_issues),
                    )

            if case.expected_warning_issues:
                actual_warning_issues = (
                    [issue.error_label for issue in validation_report.warning_issues]
                    if validation_report is not None
                    else []
                )
                if actual_warning_issues != case.expected_warning_issues:
                    self._append_issue(
                        issues,
                        case,
                        "expected_warning_issues",
                        " | ".join(case.expected_warning_issues),
                        " | ".join(actual_warning_issues),
                    )

            if case.expected_template_id is not None:
                actual_template_id = (
                    result.parse_traces[0].template_id if result.parse_traces else "(missing)"
                )
                if actual_template_id != case.expected_template_id:
                    self._append_issue(
                        issues,
                        case,
                        "expected_template_id",
                        case.expected_template_id,
                        actual_template_id or "(missing)",
                    )

            if case.expected_dsl is not None:
                actual_dsl = result.rules[0].dsl if result.rules else "(missing)"
                if actual_dsl != case.expected_dsl:
                    self._append_issue(
                        issues,
                        case,
                        "expected_dsl",
                        case.expected_dsl,
                        actual_dsl,
                    )

        return ValidationReport(
            validation_set_id=validation_set.validation_set_id,
            passed=not issues,
            issues=issues,
        )
