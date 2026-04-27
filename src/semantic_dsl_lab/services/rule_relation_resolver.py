from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.link import Link, LinkStatus
from semantic_dsl_lab.models.rule import Rule


class RuleRelationResolver:
    """全 Rule 生成後に Rule 間 link 候補を推定する service。"""

    RELATION_PATTERNS: tuple[tuple[str, str, float, LinkStatus], ...] = (
        ("ただし", "exception_of", 0.72, "candidate"),
        ("上記", "refers_to", 0.68, "needs_review"),
        ("当該", "refers_to", 0.66, "needs_review"),
        ("同様", "same_as", 0.64, "needs_review"),
    )

    def resolve(
        self,
        rules: list[Rule],
        fragments_by_rule_id: dict[str, AnalysisFragment],
    ) -> list[Link]:
        """照応・例外表現から Rule 間 relation の候補を作る。"""
        links: list[Link] = []
        for index, rule in enumerate(rules):
            if index == 0:
                continue
            fragment = fragments_by_rule_id.get(rule.rule_id)
            if fragment is None:
                continue
            previous_rule = rules[index - 1]
            for marker, relation_role, confidence, status in self.RELATION_PATTERNS:
                if marker not in fragment.text:
                    continue
                links.append(
                    Link(
                        link_id=f"L-{rule.rule_id}-REL-{len(links) + 1:02d}",
                        from_type="rule",
                        from_id=rule.rule_id,
                        to_type="rule",
                        to_id=previous_rule.rule_id,
                        role=relation_role,
                        confidence=confidence,
                        status=status,
                        source="heuristic",
                        evidence=[f"surface:{marker}", f"fragment:{fragment.fragment_id}"],
                    )
                )
                break
        return links
