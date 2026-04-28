from typing import Literal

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


class ParsedChunk(BaseModel):
    """token 群をまとめた候補 chunk。"""

    chunk_id: str
    surface: str
    lemma: str
    normalized: str
    chunk_type: Literal["noun_chunk", "predicate", "code", "unknown"]
    token_ids: list[str] = Field(default_factory=list)
    char_start: int
    char_end: int
    score: float = 0.0
    features: list[str] = Field(default_factory=list)


class ShallowRole(BaseModel):
    """助詞パターンから得た浅い役割。"""

    role_id: str
    role: Literal[
        "subject",
        "object",
        "tool",
        "context",
        "source",
        "destination",
        "role_context",
        "action",
        "event",
        "result",
    ]
    surface: str
    lemma: str
    source_chunk_id: str | None = None
    source_token_ids: list[str] = Field(default_factory=list)
    char_start: int
    char_end: int
    confidence: float = 0.0
    evidence: list[str] = Field(default_factory=list)


class ParseResult(BaseModel):
    """fragment 単位の解析結果。"""

    fragment_id: str
    text: str
    backend: str
    tokens: list[ParsedToken] = Field(default_factory=list)
    chunks: list[ParsedChunk] = Field(default_factory=list)
    shallow_roles: list[ShallowRole] = Field(default_factory=list)
    dependencies: list[ParsedDependency] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
