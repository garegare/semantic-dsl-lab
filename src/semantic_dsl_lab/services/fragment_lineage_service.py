from __future__ import annotations

from semantic_dsl_lab.models.diff import FragmentDiff
from semantic_dsl_lab.models.fragment import AnalysisFragment, FragmentDiffStatus
from semantic_dsl_lab.models.rule import Rule


class FragmentLineageService:
    """旧新 fragment 間で永続 ID と revision を引き継ぐ。"""

    def apply(
        self,
        old_fragments: list[AnalysisFragment],
        new_fragments: list[AnalysisFragment],
        old_rules: list[Rule],
        new_rules: list[Rule],
        fragment_diffs: list[FragmentDiff],
    ) -> None:
        _ = old_rules
        old_by_id = {fragment.fragment_id: fragment for fragment in old_fragments}
        new_by_id = {fragment.fragment_id: fragment for fragment in new_fragments}
        new_rule_by_fragment = {
            rule.fragment_id: rule for rule in new_rules if rule.fragment_id is not None
        }

        for fragment in old_fragments:
            if fragment.lineage_id is None:
                fragment.lineage_id = fragment.fragment_id
            if fragment.diff_status is None:
                fragment.diff_status = "unchanged"

        for fragment in new_fragments:
            if fragment.lineage_id is None:
                fragment.lineage_id = fragment.fragment_id

        next_id = self._next_fragment_number([fragment.fragment_id for fragment in old_fragments])

        for fragment_diff in fragment_diffs:
            if fragment_diff.old_fragment_id is not None:
                old_fragment = old_by_id.get(fragment_diff.old_fragment_id)
                if old_fragment is not None:
                    old_fragment.diff_status = self._resolved_status(fragment_diff)
                    if fragment_diff.diff_type == "removed":
                        old_fragment.status = "deprecated"

            if fragment_diff.new_fragment_id is None:
                continue

            new_fragment = new_by_id.get(fragment_diff.new_fragment_id)
            if new_fragment is None:
                continue

            if fragment_diff.old_fragment_id is None:
                provisional_id = new_fragment.fragment_id
                new_fragment.fragment_id = f"AF-{next_id:04d}"
                next_id += 1
                new_fragment.lineage_id = new_fragment.fragment_id
                new_fragment.previous_fragment_id = None
                new_fragment.previous_fragment_revision = None
                new_fragment.previous_source_fingerprint = None
                new_fragment.fragment_revision = 1
                new_fragment.diff_status = "added"
                fragment_diff.new_fragment_id = new_fragment.fragment_id
                new_rule = new_rule_by_fragment.get(provisional_id)
                if new_rule is not None:
                    self._sync_rule_fragment_identity(new_rule, new_fragment)
                continue

            old_fragment = old_by_id.get(fragment_diff.old_fragment_id)
            if old_fragment is None:
                continue

            provisional_id = new_fragment.fragment_id
            new_fragment.lineage_id = old_fragment.lineage_id or old_fragment.fragment_id
            new_fragment.fragment_id = old_fragment.fragment_id
            new_fragment.previous_fragment_id = (
                old_fragment.fragment_id
                if old_fragment.fragment_id != new_fragment.fragment_id
                else None
            )
            new_fragment.previous_fragment_revision = old_fragment.fragment_revision
            new_fragment.previous_source_fingerprint = old_fragment.source_fingerprint
            new_fragment.fragment_revision = self._resolved_revision(old_fragment, fragment_diff)
            new_fragment.diff_status = self._resolved_status(fragment_diff)
            fragment_diff.new_fragment_id = new_fragment.fragment_id

            new_rule = new_rule_by_fragment.get(provisional_id)
            if new_rule is not None:
                self._sync_rule_fragment_identity(new_rule, new_fragment)

    @staticmethod
    def _resolved_revision(old_fragment: AnalysisFragment, fragment_diff: FragmentDiff) -> int:
        if fragment_diff.diff_type in {"text_changed"}:
            return old_fragment.fragment_revision + 1
        return old_fragment.fragment_revision

    @staticmethod
    def _resolved_status(fragment_diff: FragmentDiff) -> FragmentDiffStatus:
        if fragment_diff.diff_type == "possibly_same":
            return "text_changed"
        return fragment_diff.diff_type

    @staticmethod
    def _sync_rule_fragment_identity(rule: Rule, fragment: AnalysisFragment) -> None:
        old_fragment_id = rule.fragment_id
        rule.fragment_id = fragment.fragment_id
        rule.fragment_key = fragment.fragment_key
        rule.source_fingerprint = fragment.source_fingerprint
        if old_fragment_id is not None:
            rule.source_refs = [
                fragment.fragment_id if value == old_fragment_id else value
                for value in rule.source_refs
            ]
        rule.ast_id = f"AST-{fragment.fragment_id}"
        rule.ast_key = rule.ast.ast_key
        rule.ast.ast_id = rule.ast_id
        rule.ast.provenance.source_fragment_id = fragment.fragment_id
        rule.ast.provenance.source_fragment_key = fragment.fragment_key
        rule.ast.provenance.source_fingerprint = fragment.source_fingerprint

    @staticmethod
    def _next_fragment_number(fragment_ids: list[str]) -> int:
        numbers = []
        for fragment_id in fragment_ids:
            if fragment_id.startswith("AF-"):
                suffix = fragment_id.removeprefix("AF-")
                if suffix.isdigit():
                    numbers.append(int(suffix))
        return max(numbers, default=0) + 1
