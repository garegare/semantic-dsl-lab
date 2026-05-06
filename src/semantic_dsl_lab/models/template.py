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
    required_bindings: list[str] = Field(default_factory=list)
    optional_bindings: list[str] = Field(default_factory=list)


class TemplateBinding(BaseModel):
    """template 適用後に AST へ渡す束縛値。"""

    name: str
    value: str
    source: str
    source_text: str | None = None
    score: float = 0.0
    evidence_refs: list[str] = Field(default_factory=list)


class TemplateCandidateScore(BaseModel):
    """各 template 候補の評価結果。"""

    template_id: str
    matched: bool = False
    score: float = 0.0
    reasons: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)


class TemplateMatchResult(BaseModel):
    """template 選択結果と AST 構築用 binding をまとめた中間結果。"""

    template_id: str | None = None
    matched: bool = False
    score: float = 0.0
    reasons: list[str] = Field(default_factory=list)
    bindings: list[TemplateBinding] = Field(default_factory=list)
    missing_bindings: list[str] = Field(default_factory=list)
    candidate_scores: list[TemplateCandidateScore] = Field(default_factory=list)
