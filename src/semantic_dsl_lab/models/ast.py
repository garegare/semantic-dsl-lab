from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class AstNodeBase(BaseModel):
    """全 AST ノードが共通で持つ基底情報。"""

    op: str
    source_fragment_id: str | None = None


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


class MayNode(AstNodeBase):
    """許可ルールを表す。"""

    op: Literal["MAY"]
    actor: str
    action: str
    object: str


class UpdateNode(AstNodeBase):
    """属性更新ルールを表す。"""

    op: Literal["UPDATE"]
    actor: str
    attribute: str
    target: str | None = None


class WhenNode(AstNodeBase):
    """条件と本体ルールを結ぶ。"""

    op: Literal["WHEN"]
    condition: AstNode
    rule: AstNode


class ExceptNode(AstNodeBase):
    """既存 rule に対する例外を表す。"""

    op: Literal["EXCEPT"]
    rule_ref: str
    target: AstNode


AstNode = Annotated[
    EventNode
    | StateNode
    | TargetNode
    | ConsecutiveNode
    | CountNode
    | ShallNode
    | MayNode
    | UpdateNode
    | WhenNode
    | ExceptNode,
    Field(discriminator="op"),
]
# op を discriminator にして、JSON から安全に復元できるようにする。
