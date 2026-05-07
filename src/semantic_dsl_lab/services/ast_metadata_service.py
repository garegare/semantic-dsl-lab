from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from semantic_dsl_lab.models.ast import AstNode
from semantic_dsl_lab.models.fragment import AnalysisFragment


class AstMetadataService:
    """AST root の stable metadata と semantic slot を扱う。"""

    EXCLUDED_KEYS = {"ast_id", "ast_key", "provenance"}

    @classmethod
    def canonicalize_ast(cls, ast: AstNode) -> dict[str, Any]:
        payload = ast.model_dump(mode="python")
        normalized = cls._normalize_payload(payload)
        assert isinstance(normalized, dict)
        return normalized

    @classmethod
    def build_ast_key(cls, ast: AstNode) -> str:
        canonical = cls.canonicalize_ast(ast)
        serialized = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @classmethod
    def assign_metadata(cls, ast: AstNode, fragment: AnalysisFragment) -> AstNode:
        ast.ast_id = f"AST-{fragment.fragment_id}"
        ast.ast_key = cls.build_ast_key(ast)
        ast.provenance.source_fragment_id = fragment.fragment_id
        ast.provenance.source_fragment_key = fragment.fragment_key
        ast.provenance.source_fingerprint = fragment.source_fingerprint
        return ast

    @classmethod
    def semantic_slots(cls, ast: AstNode) -> dict[str, str | None]:
        slots: dict[str, str | None] = {
            "operator": None,
            "actor": None,
            "action": None,
            "object": None,
            "condition": None,
            "result": None,
        }
        cls._fill_semantic_slots(ast, slots)
        return slots

    @classmethod
    def _fill_semantic_slots(cls, ast: AstNode, slots: dict[str, str | None]) -> None:
        if ast.op == "WHEN":
            slots["condition"] = cls._subtree_key(ast.condition)
            cls._fill_semantic_slots(ast.rule, slots)
            return
        slots["operator"] = ast.op
        for name in ("actor", "action", "object", "result"):
            value = getattr(ast, name, None)
            if isinstance(value, str):
                slots[name] = value
        attribute = getattr(ast, "attribute", None)
        if isinstance(attribute, str):
            slots["object"] = attribute
        target = getattr(ast, "target", None)
        if isinstance(target, str) and slots["object"] is None:
            slots["object"] = target
        if ast.op == "EVENT":
            slots["action"] = ast.action
            slots["result"] = ast.result
        if ast.op == "STATE":
            slots["object"] = ast.entity
            slots["result"] = ast.state

    @classmethod
    def _subtree_key(cls, ast: AstNode) -> str:
        serialized = json.dumps(cls.canonicalize_ast(ast), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @classmethod
    def _normalize_payload(cls, payload: Any) -> Any:
        if isinstance(payload, Mapping):
            return {
                key: cls._normalize_payload(value)
                for key, value in sorted(payload.items())
                if key not in cls.EXCLUDED_KEYS
                and not (
                    key == "source_text"
                    and "kind" in payload
                    and "value" in payload
                )
            }
        if isinstance(payload, list):
            return [cls._normalize_payload(value) for value in payload]
        return payload
