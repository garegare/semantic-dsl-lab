from semantic_dsl_lab.models.ast import AstNode
from semantic_dsl_lab.models.rule import Rule, RuleStatus


class RuleService:
    """AST 候補を Rule モデルへ確定する service。"""

    @staticmethod
    def _dedupe(values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))

    def create(
        self,
        rule_id: str,
        source_ref: str,
        source_text: str,
        fragment_id: str,
        ast: AstNode,
        confidence: float,
        unresolved: list[str],
    ) -> Rule:
        """AST候補を Rule として確定する。"""
        status: RuleStatus = "draft" if confidence >= 0.85 and not unresolved else "needs_review"
        return Rule(
            rule_id=rule_id,
            source_ref=source_ref,
            source_refs=self._dedupe([source_ref, fragment_id]),
            source_text=source_text,
            fragment_id=fragment_id,
            fragment_key=ast.provenance.source_fragment_key,
            source_fingerprint=ast.provenance.source_fingerprint,
            ast_id=ast.ast_id,
            ast_key=ast.ast_key,
            ast=ast,
            confidence=confidence,
            unresolved=self._dedupe(unresolved),
            status=status,
        )
