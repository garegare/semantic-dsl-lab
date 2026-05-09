from typing import Literal

from pydantic import BaseModel

FragmentNeedsContextLabel = Literal[
    "needs_previous_rule",
    "needs_previous_reference",
    "needs_similarity_reference",
    "needs_exception_scope",
]

FragmentBlockingIssueLabel = Literal[
    "condition clause remained unsplit",
    "missing_list_parent_context",
]

FragmentWarningIssueLabel = Literal[
    "context dependency detected",
    "condition-like clause may need split",
    "parallel clause may need split",
    "merge happened without explicit split rationale",
    "unresolved_exception_scope",
    "unresolved_previous_reference",
    "unresolved_similarity_reference",
    "missing_table_header_context",
    "ambiguous_note_scope",
]

DocumentBlockingIssueLabel = Literal[
    "empty_text_block",
    "missing_list_parent_context",
    "missing_parent_block",
]

DocumentWarningIssueLabel = Literal[
    "missing_heading_context",
    "missing_table_header_context",
]

ValidationErrorLabel = Literal[
    "needs_previous_rule",
    "needs_previous_reference",
    "needs_similarity_reference",
    "needs_exception_scope",
    "condition clause remained unsplit",
    "missing_list_parent_context",
    "context dependency detected",
    "condition-like clause may need split",
    "parallel clause may need split",
    "merge happened without explicit split rationale",
    "unresolved_exception_scope",
    "unresolved_previous_reference",
    "unresolved_similarity_reference",
    "missing_table_header_context",
    "ambiguous_note_scope",
    "empty_text_block",
    "missing_parent_block",
    "missing_heading_context",
]

ValidationSeverity = Literal["needs_context", "blocking", "warning"]


class ValidationIssue(BaseModel):
    """型付き validation issue。"""

    error_label: ValidationErrorLabel
    severity: ValidationSeverity
