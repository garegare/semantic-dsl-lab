from semantic_dsl_lab.models.ast import (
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

    def build(self, rule: Rule) -> list[Link]:
        """Rule AST を走査して concept / result への link を作る。"""
        links: list[Link] = []

        def visit(node, role: str) -> None:
            # role は AST 上の位置を表し、後段の検索や文書再構成で使う。
            if isinstance(node, EventNode):
                links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="concept", to_id=node.action, role=f"{role}.action"))
                if node.result:
                    links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="result", to_id=node.result, role=f"{role}.result"))
            elif isinstance(node, StateNode):
                links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="concept", to_id=node.entity, role=f"{role}.entity"))
            elif isinstance(node, TargetNode):
                links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="concept", to_id=node.concept, role=role))
            elif isinstance(node, (ConsecutiveNode, CountNode)):
                visit(node.target, role)
            elif isinstance(node, (ShallNode, MayNode)):
                for field_name in ("actor", "action", "object"):
                    links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="concept", to_id=getattr(node, field_name), role=field_name))
            elif isinstance(node, UpdateNode):
                links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="concept", to_id=node.actor, role="actor"))
                links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="concept", to_id=node.attribute, role="attribute"))
                if node.target:
                    links.append(Link(link_id=f"L-{len(links)+1:03d}", from_type="rule", from_id=rule.rule_id, to_type="concept", to_id=node.target, role="target"))
            elif isinstance(node, WhenNode):
                visit(node.condition, "condition")
                visit(node.rule, "rule")
            elif isinstance(node, ExceptNode):
                visit(node.target, "exception")

        visit(rule.ast, "root")
        return links
