from semantic_dsl_lab.models.ast import (
    AstModifier,
    AstNode,
    ClearNode,
    ConsecutiveNode,
    CountNode,
    EventNode,
    ExceptNode,
    MayNode,
    MustNotNode,
    SetNode,
    ShallNode,
    ShouldNode,
    StateNode,
    TargetNode,
    UpdateNode,
    WhenNode,
)


class DslRendererService:
    """AST を DSL 文字列へレンダリングする service。"""

    @staticmethod
    def _render_modifiers(modifiers: list[AstModifier]) -> str:
        if not modifiers:
            return ""
        rendered = ", ".join(f"{modifier.kind}={modifier.value}" for modifier in modifiers)
        return f", modifiers=[{rendered}]"

    def render(self, node: AstNode) -> str:
        """AST を確認用 DSL 文字列へ変換する。"""
        if isinstance(node, EventNode):
            suffix = f", {node.result}" if node.result else ""
            return f"EVENT({node.action}{suffix})"
        if isinstance(node, StateNode):
            return f"STATE({node.entity}, {node.state})"
        if isinstance(node, TargetNode):
            return f"TARGET({node.concept})"
        if isinstance(node, ConsecutiveNode):
            return f"CONSECUTIVE({self.render(node.target)})"
        if isinstance(node, CountNode):
            return f"COUNT({self.render(node.target)}, {node.value})"
        if isinstance(node, ShallNode):
            return (
                f"SHALL({node.actor}, {node.action}, {node.object}"
                f"{self._render_modifiers(node.modifiers)})"
            )
        if isinstance(node, MayNode):
            return (
                f"MAY({node.actor}, {node.action}, {node.object}"
                f"{self._render_modifiers(node.modifiers)})"
            )
        if isinstance(node, MustNotNode):
            return (
                f"MUST_NOT({node.actor}, {node.action}, {node.object}"
                f"{self._render_modifiers(node.modifiers)})"
            )
        if isinstance(node, ShouldNode):
            return (
                f"SHOULD({node.actor}, {node.action}, {node.object}"
                f"{self._render_modifiers(node.modifiers)})"
            )
        if isinstance(node, UpdateNode):
            return (
                f"UPDATE({node.actor}, {node.attribute}, {node.target}"
                f"{self._render_modifiers(node.modifiers)})"
            )
        if isinstance(node, SetNode):
            return (
                f"SET({node.actor}, {node.attribute}, {node.target}"
                f"{self._render_modifiers(node.modifiers)})"
            )
        if isinstance(node, ClearNode):
            return (
                f"CLEAR({node.actor}, {node.attribute}, {node.target}"
                f"{self._render_modifiers(node.modifiers)})"
            )
        if isinstance(node, WhenNode):
            return f"WHEN({self.render(node.condition)}, {self.render(node.rule)})"
        if isinstance(node, ExceptNode):
            return f"EXCEPT({self.render(node.target)})"
        # 新しいノードを追加した時に未対応をすぐ見つける。
        raise TypeError(f"Unsupported node type: {type(node)!r}")
