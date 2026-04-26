from pydantic import BaseModel, Field

from semantic_dsl_lab.models.document_block import DocumentBlockExpectation


class ValidationCase(BaseModel):
    """回帰確認に使う1ケース。"""

    case_id: str
    source_text: str
    expected_blocks: list[DocumentBlockExpectation] = Field(default_factory=list)
    expected_fragments: list[str] = Field(default_factory=list)
    expected_needs_context: list[str] = Field(default_factory=list)
    expected_blocking_issues: list[str] = Field(default_factory=list)
    expected_warning_issues: list[str] = Field(default_factory=list)
    expected_template_id: str | None = None
    expected_dsl: str | None = None


class ValidationSet(BaseModel):
    """template や profile の変更を検証する固定サンプル群。"""

    validation_set_id: str
    name: str
    document_class: str
    cases: list[ValidationCase] = Field(default_factory=list)
    status: str = "active"
