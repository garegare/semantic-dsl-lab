from pydantic import BaseModel, Field


class ParsedToken(BaseModel):
    """形態素解析で得た token。"""

    token_id: str
    surface: str
    lemma: str
    normalized: str
    pos: str
    pos_detail: str = ""
    char_start: int
    char_end: int
    features: list[str] = Field(default_factory=list)
    is_stopword: bool = False


class ParsedDependency(BaseModel):
    """係り受け解析の結果を後段に渡すための DTO。"""

    dependency_id: str
    from_token_id: str
    to_token_id: str
    label: str
    confidence: float = 0.0


class ParseResult(BaseModel):
    """fragment 単位の解析結果。"""

    fragment_id: str
    text: str
    backend: str
    tokens: list[ParsedToken] = Field(default_factory=list)
    dependencies: list[ParsedDependency] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
