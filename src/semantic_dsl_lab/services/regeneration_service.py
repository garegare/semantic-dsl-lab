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


class RegenerationService:
    """AST から review 用自然文を再生成する service。"""

    CONCEPT_LABELS = {
        "C_LOGIN": "ログイン",
        "C_SYSTEM": "システム",
        "C_ACCOUNT": "アカウント",
        "C_ADMIN": "管理者",
        "C_ADMIN_ACCOUNT": "管理者アカウント",
        "C_LOCK": "ロック",
        "C_UNLOCK": "ロック解除",
        "C_LAST_LOGIN_AT": "最終ログイン日時",
        "C_CODE": "コード",
        "C_API": "API",
        "C_SAFELY": "安全に",
        "C_AUDIT": "監査",
        "C_ADMIN_SCREEN": "管理画面",
        "C_SERVER": "サーバー",
        "C_PERIODICALLY": "定期的に",
        "C_ENCRYPT": "暗号化",
        "C_INCIDENT": "障害",
        "C_STORE": "保存",
    }
    RESULT_LABELS = {
        "RESULT_SUCCESS": "成功",
        "RESULT_FAILURE": "失敗",
        "RESULT_CANCELLED": "取消",
        "RESULT_EXPIRED": "期限切れ",
        "RESULT_REJECTED": "却下",
    }
    STATE_LABELS = {
        "LOCKED": "ロックされた",
    }

    def _label(self, value: str | None) -> str:
        if value is None:
            return ""
        return self.CONCEPT_LABELS.get(value, self.RESULT_LABELS.get(value, value))

    def _render_condition(self, node: AstNode) -> str:
        if isinstance(node, CountNode) and isinstance(node.target, ConsecutiveNode):
            target = node.target.target
            if isinstance(target, EventNode):
                action = self._label(target.action)
                result = self._label(target.result)
                if result:
                    return f"{action}が{node.value}回連続で{result}した場合"
                return f"{action}が{node.value}回連続した場合"
        if isinstance(node, EventNode):
            action = self._label(node.action)
            result = self._label(node.result)
            if result:
                return f"{action}に{result}した場合"
            return f"{action}した場合"
        if isinstance(node, StateNode):
            entity = self._label(node.entity)
            state = self.STATE_LABELS.get(node.state, node.state)
            return f"{state}{entity}は"
        return "条件成立時"

    def _render_norm(self, actor: str, action: str, obj: str, suffix: str) -> str:
        return f"{self._label(actor)}は{self._label(obj)}を{self._label(action)}{suffix}"

    def _render_update(self, actor: str, attribute: str, target: str | None, verb: str) -> str:
        target_label = self._label(target)
        if target_label:
            return f"{self._label(actor)}は{target_label}の{self._label(attribute)}を{verb}"
        return f"{self._label(actor)}は{self._label(attribute)}を{verb}"

    def _render_modifier_prefix(self, modifiers: list[AstModifier]) -> str:
        if not modifiers:
            return ""
        surfaces = [
            modifier.source_text or self._label(modifier.value)
            for modifier in modifiers
            if modifier.source_text or modifier.value
        ]
        return f"{'、'.join(surfaces)}、" if surfaces else ""

    def regenerate(self, node: AstNode) -> str:
        """AST から review 用の自然文を再生成する。"""
        if isinstance(node, WhenNode):
            return f"{self._render_condition(node.condition)}、{self.regenerate(node.rule)}"
        if isinstance(node, ShallNode):
            return self._render_modifier_prefix(node.modifiers) + self._render_norm(
                node.actor, node.action, node.object, "しなければならない。"
            )
        if isinstance(node, MayNode):
            return self._render_modifier_prefix(node.modifiers) + self._render_norm(
                node.actor, node.action, node.object, "できる。"
            )
        if isinstance(node, MustNotNode):
            return self._render_modifier_prefix(node.modifiers) + self._render_norm(
                node.actor, node.action, node.object, "してはならない。"
            )
        if isinstance(node, ShouldNode):
            return self._render_modifier_prefix(node.modifiers) + self._render_norm(
                node.actor, node.action, node.object, "することが望ましい。"
            )
        if isinstance(node, UpdateNode):
            return self._render_modifier_prefix(node.modifiers) + self._render_update(
                node.actor, node.attribute, node.target, "更新しなければならない。"
            )
        if isinstance(node, SetNode):
            return self._render_modifier_prefix(node.modifiers) + self._render_update(
                node.actor, node.attribute, node.target, "設定しなければならない。"
            )
        if isinstance(node, ClearNode):
            return self._render_modifier_prefix(node.modifiers) + self._render_update(
                node.actor, node.attribute, node.target, "解除しなければならない。"
            )
        if isinstance(node, ExceptNode) and isinstance(node.target, TargetNode):
            return f"ただし、{self._label(node.target.concept)}は対象外とする。"
        # 未対応ノードは明示的に分かる文字列にしておく。
        return "再生成未対応"
