from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.fragment import Span

AstModifierKind = Literal[
    "condition",
    "scope",
    "medium",
    "via",
    "using",
    "location",
    "interface",
    "timing",
    "purpose",
    "manner",
    "constraint",
    "frequency",
    "sequence",
]


class AstNodeProvenance(BaseModel):
    """AST ノードがどの文脈から得られたかを表す。"""

    source_fragment_id: str | None = None
    source_fragment_key: str | None = None
    source_fingerprint: str | None = None
    source_block_id: str | None = None
    span: Span | None = None
    evidence_refs: list[str] = Field(default_factory=list)


class AstNodeBase(BaseModel):
    """全 AST ノードが共通で持つ基底情報。"""

    op: str
    ast_id: str | None = None
    ast_key: str | None = None
    provenance: AstNodeProvenance = Field(default_factory=AstNodeProvenance)


class AstModifier(BaseModel):
    """Rule 系 AST node に付随する意味修飾句を表す。"""

    kind: AstModifierKind
    value: str
    source_text: str | None = None


class EventNode(AstNodeBase):
    """イベントと結果の組を表す。"""

    op: Literal["EVENT"]
    action: str
    result: str | None = None


class StateNode(AstNodeBase):
    """エンティティの状態条件を表す。"""

    op: Literal["STATE"]
    entity: str
    state: str


class TargetNode(AstNodeBase):
    """例外や適用対象としての concept を表す。"""

    op: Literal["TARGET"]
    concept: str


class ConsecutiveNode(AstNodeBase):
    """対象イベントの連続性を表す。"""

    op: Literal["CONSECUTIVE"]
    target: AstNode


class CountNode(AstNodeBase):
    """対象の出現回数条件を表す。"""

    op: Literal["COUNT"]
    target: AstNode
    value: int


class ShallNode(AstNodeBase):
    """義務ルールを表す。"""

    op: Literal["SHALL"]
    actor: str
    action: str
    object: str
    modifiers: list[AstModifier] = Field(default_factory=list)


class MayNode(AstNodeBase):
    """許可ルールを表す。"""

    op: Literal["MAY"]
    actor: str
    action: str
    object: str
    modifiers: list[AstModifier] = Field(default_factory=list)


class MustNotNode(AstNodeBase):
    """禁止ルールを表す。"""

    op: Literal["MUST_NOT"]
    actor: str
    action: str
    object: str
    modifiers: list[AstModifier] = Field(default_factory=list)


class ShouldNode(AstNodeBase):
    """推奨ルールを表す。"""

    op: Literal["SHOULD"]
    actor: str
    action: str
    object: str
    modifiers: list[AstModifier] = Field(default_factory=list)


class UpdateNode(AstNodeBase):
    """属性更新ルールを表す。"""

    op: Literal["UPDATE"]
    actor: str
    attribute: str
    target: str | None = None
    modifiers: list[AstModifier] = Field(default_factory=list)


class SetNode(AstNodeBase):
    """属性設定ルールを表す。"""

    op: Literal["SET"]
    actor: str
    attribute: str
    target: str | None = None
    modifiers: list[AstModifier] = Field(default_factory=list)


class ClearNode(AstNodeBase):
    """属性解除ルールを表す。"""

    op: Literal["CLEAR"]
    actor: str
    attribute: str
    target: str | None = None
    modifiers: list[AstModifier] = Field(default_factory=list)


class WhenNode(AstNodeBase):
    """条件と本体ルールを結ぶ。"""

    op: Literal["WHEN"]
    condition: AstNode
    rule: AstNode


class ExceptNode(AstNodeBase):
    """既存 rule 群に対する例外内容を表す。"""

    op: Literal["EXCEPT"]
    target: AstNode


AstNode = Annotated[
    EventNode
    | StateNode
    | TargetNode
    | ConsecutiveNode
    | CountNode
    | ShallNode
    | MayNode
    | MustNotNode
    | ShouldNode
    | UpdateNode
    | SetNode
    | ClearNode
    | WhenNode
    | ExceptNode,
    Field(discriminator="op"),
]
# op を discriminator にして、JSON から安全に復元できるようにする。
