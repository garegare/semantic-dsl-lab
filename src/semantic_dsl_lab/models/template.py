from pydantic import BaseModel, Field


class TemplateConstraint(BaseModel):
    """template 適用時の補助条件。"""
    key: str
    value: str


class TemplatePattern(BaseModel):
    """template に対応する表現例。"""
    examples: list[str] = Field(default_factory=list)
    regex: str | None = None


class TemplateDefinition(BaseModel):
    """AST 変換ルールとしての template 定義。"""
    template_id: str
    name: str
    patterns: list[TemplatePattern] = Field(default_factory=list)
    output_op: str
    constraints: list[TemplateConstraint] = Field(default_factory=list)
