from pydantic import BaseModel, Field


class CandidateEvidence(BaseModel):
    """候補がどこから得られたかを表す根拠。"""

    source: str
    detail: str
    score: float = 0.0
    source_block_id: str | None = None
    source_fragment_id: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    evidence_type: str = "fragment_text"


class CandidateNode(BaseModel):
    """辞書一致や結果語一致で見つかった候補ノード。"""

    node_id: str
    role: str
    surface: str
    concept_id: str | None = None
    result_id: str | None = None
    evidences: list[CandidateEvidence] = Field(default_factory=list)


class CandidateEdge(BaseModel):
    """候補同士の関係を表す簡易 edge。"""

    from_node_id: str
    to_node_id: str
    label: str


class CandidateSlot(BaseModel):
    """node 群を用途別にまとめる軽量 slot。"""

    name: str
    node_ids: list[str] = Field(default_factory=list)


class ResolvedSlot(BaseModel):
    """AST 構築で直接使えるように確定した slot。"""

    name: str
    value: str
    source: str
    source_text: str | None = None
    score: float = 0.0
    evidence_refs: list[str] = Field(default_factory=list)


class CandidateSignal(BaseModel):
    """template 判定用の文特徴フラグ。"""

    name: str
    value: bool = True
    source: str


class CandidateGraph(BaseModel):
    """前処理で集めた候補と特徴をまとめた中間表現。"""

    graph_id: str
    fragment_id: str
    text: str
    nodes: list[CandidateNode] = Field(default_factory=list)
    edges: list[CandidateEdge] = Field(default_factory=list)
    slots: list[CandidateSlot] = Field(default_factory=list)
    resolved_slots: list[ResolvedSlot] = Field(default_factory=list)
    signals: list[CandidateSignal] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
