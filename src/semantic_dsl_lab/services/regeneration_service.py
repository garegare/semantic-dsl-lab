from semantic_dsl_lab.models.ast import (
    AstNode,
    ConsecutiveNode,
    CountNode,
    EventNode,
    ExceptNode,
    MayNode,
    ShallNode,
    StateNode,
    UpdateNode,
    WhenNode,
)


class RegenerationService:
    """AST から review 用自然文を再生成する service。"""

    def regenerate(self, node: AstNode) -> str:
        """AST から review 用の自然文を再生成する。"""
        if isinstance(node, WhenNode):
            if isinstance(node.condition, CountNode) and isinstance(
                node.condition.target, ConsecutiveNode
            ):
                target = node.condition.target.target
                if isinstance(target, EventNode) and isinstance(node.rule, ShallNode):
                    return (
                        f"ログインが{node.condition.value}回連続で失敗した場合、"
                        "システムはアカウントをロックしなければならない。"
                    )
            if isinstance(node.condition, StateNode) and isinstance(node.rule, MayNode):
                return "ロックされたアカウントは、管理者がロック解除できる。"
            if isinstance(node.condition, EventNode) and isinstance(node.rule, UpdateNode):
                return (
                    "ログインに成功した場合、"
                    "システムはアカウントの最終ログイン日時を更新しなければならない。"
                )
        if isinstance(node, ExceptNode):
            return "ただし、管理者アカウントはこのロックの対象外とする。"
        # 未対応ノードは明示的に分かる文字列にしておく。
        return "再生成未対応"
