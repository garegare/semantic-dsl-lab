from semantic_dsl_lab.models.ast import (
    AstNode,
    ConsecutiveNode,
    CountNode,
    EventNode,
    ExceptNode,
    MayNode,
    ShallNode,
    StateNode,
    TargetNode,
    UpdateNode,
    WhenNode,
)
from semantic_dsl_lab.models.link import Link
from semantic_dsl_lab.models.rule import Rule


class LinkService:
    """Rule AST から concept / result link を生成する service。"""

    @staticmethod
    def _append_link(
        links: list[Link],
        rule_id: str,
        to_type: str,
        to_id: str,
        role: str,
    ) -> None:
        """link_id を採番しながら link を追加する。"""
        links.append(
            Link(
                link_id=f"L-{len(links) + 1:03d}",
                from_type="rule",
                from_id=rule_id,
                to_type=to_type,
                to_id=to_id,
                role=role,
            )
        )

    def build(self, rule: Rule) -> list[Link]:
        """Rule AST を走査して concept / result への link を作る。"""
        links: list[Link] = []

        def visit(node: AstNode, role: str) -> None:
            # role は AST 上の位置を表し、後段の検索や文書再構成で使う。
            if isinstance(node, EventNode):
                self._append_link(links, rule.rule_id, "concept", node.action, f"{role}.action")
                if node.result:
                    self._append_link(links, rule.rule_id, "result", node.result, f"{role}.result")
            elif isinstance(node, StateNode):
                self._append_link(links, rule.rule_id, "concept", node.entity, f"{role}.entity")
            elif isinstance(node, TargetNode):
                self._append_link(links, rule.rule_id, "concept", node.concept, role)
            elif isinstance(node, (ConsecutiveNode, CountNode)):
                visit(node.target, role)
            elif isinstance(node, (ShallNode, MayNode)):
                for field_name in ("actor", "action", "object"):
                    self._append_link(
                        links,
                        rule.rule_id,
                        "concept",
                        getattr(node, field_name),
                        field_name,
                    )
            elif isinstance(node, UpdateNode):
                self._append_link(links, rule.rule_id, "concept", node.actor, "actor")
                self._append_link(links, rule.rule_id, "concept", node.attribute, "attribute")
                if node.target:
                    self._append_link(links, rule.rule_id, "concept", node.target, "target")
            elif isinstance(node, WhenNode):
                visit(node.condition, "condition")
                visit(node.rule, "rule")
            elif isinstance(node, ExceptNode):
                visit(node.target, "exception")

        visit(rule.ast, "root")
        return links
