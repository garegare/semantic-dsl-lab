from __future__ import annotations

from typing import Literal

from semantic_dsl_lab.models.diff import AstDiff, FragmentDiff
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.services.ast_metadata_service import AstMetadataService


class AstDiffService:
    """AST 差分を意味差分として計算する。"""

    def compare(
        self,
        old_rules: list[Rule],
        new_rules: list[Rule],
        fragment_diffs: list[FragmentDiff],
    ) -> list[AstDiff]:
        diffs: list[AstDiff] = []
        old_by_fragment = {
            rule.fragment_id: rule for rule in old_rules if rule.fragment_id is not None
        }
        new_by_fragment = {
            rule.fragment_id: rule for rule in new_rules if rule.fragment_id is not None
        }
        matched_old: set[str] = set()
        matched_new: set[str] = set()

        for fragment_diff in fragment_diffs:
            old_rule = (
                old_by_fragment.get(fragment_diff.old_fragment_id)
                if fragment_diff.old_fragment_id is not None
                else None
            )
            new_rule = (
                new_by_fragment.get(fragment_diff.new_fragment_id)
                if fragment_diff.new_fragment_id is not None
                else None
            )
            if old_rule is None and new_rule is None:
                continue
            if old_rule is None and new_rule is not None:
                matched_new.add(new_rule.rule_id)
                diffs.append(
                    AstDiff(
                        diff_id=f"AD-{len(diffs) + 1:03d}",
                        new_ast_id=new_rule.ast_id,
                        new_ast_key=new_rule.ast_key,
                        diff_type="added",
                        impact_level="medium",
                        source_fragment_diff_id=fragment_diff.diff_id,
                        evidence=["rule_only_in_new_document"],
                    )
                )
                continue
            if old_rule is not None and new_rule is None:
                matched_old.add(old_rule.rule_id)
                diffs.append(
                    AstDiff(
                        diff_id=f"AD-{len(diffs) + 1:03d}",
                        old_ast_id=old_rule.ast_id,
                        old_ast_key=old_rule.ast_key,
                        diff_type="removed",
                        impact_level="medium",
                        source_fragment_diff_id=fragment_diff.diff_id,
                        evidence=["rule_only_in_old_document"],
                    )
                )
                continue

            assert old_rule is not None
            assert new_rule is not None
            matched_old.add(old_rule.rule_id)
            matched_new.add(new_rule.rule_id)
            if old_rule.ast_key == new_rule.ast_key:
                diffs.append(
                    AstDiff(
                        diff_id=f"AD-{len(diffs) + 1:03d}",
                        old_ast_id=old_rule.ast_id,
                        new_ast_id=new_rule.ast_id,
                        old_ast_key=old_rule.ast_key,
                        new_ast_key=new_rule.ast_key,
                        diff_type="unchanged",
                        impact_level="none",
                        source_fragment_diff_id=fragment_diff.diff_id,
                        evidence=["ast_key_match"],
                    )
                )
                continue

            changed_slots = self._changed_slots(old_rule, new_rule)
            diffs.append(
                AstDiff(
                    diff_id=f"AD-{len(diffs) + 1:03d}",
                    old_ast_id=old_rule.ast_id,
                    new_ast_id=new_rule.ast_id,
                    old_ast_key=old_rule.ast_key,
                    new_ast_key=new_rule.ast_key,
                    diff_type="modified",
                    changed_slots=changed_slots,
                    impact_level=self._impact_level(changed_slots),
                    source_fragment_diff_id=fragment_diff.diff_id,
                    evidence=[
                        "ast_key_changed",
                        *[f"slot_changed:{slot}" for slot in changed_slots],
                    ],
                )
            )

        for rule in old_rules:
            if rule.rule_id in matched_old:
                continue
            diffs.append(
                AstDiff(
                    diff_id=f"AD-{len(diffs) + 1:03d}",
                    old_ast_id=rule.ast_id,
                    old_ast_key=rule.ast_key,
                    diff_type="removed",
                    impact_level="medium",
                    evidence=["unmatched_old_rule"],
                )
            )
        for rule in new_rules:
            if rule.rule_id in matched_new:
                continue
            diffs.append(
                AstDiff(
                    diff_id=f"AD-{len(diffs) + 1:03d}",
                    new_ast_id=rule.ast_id,
                    new_ast_key=rule.ast_key,
                    diff_type="added",
                    impact_level="medium",
                    evidence=["unmatched_new_rule"],
                )
            )
        return diffs

    @staticmethod
    def _changed_slots(old_rule: Rule, new_rule: Rule) -> list[str]:
        old_slots = AstMetadataService.semantic_slots(old_rule.ast)
        new_slots = AstMetadataService.semantic_slots(new_rule.ast)
        return [
            slot
            for slot in ("operator", "actor", "action", "object", "condition", "result")
            if old_slots.get(slot) != new_slots.get(slot)
        ]

    @staticmethod
    def _impact_level(
        changed_slots: list[str],
    ) -> Literal["none", "low", "medium", "high"]:
        if not changed_slots:
            return "none"
        if any(slot in {"operator", "condition", "result"} for slot in changed_slots):
            return "high"
        if any(slot in {"action", "object"} for slot in changed_slots):
            return "medium"
        return "low"
