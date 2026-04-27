from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.link import Link, LinkStatus
from semantic_dsl_lab.models.rule import Rule


class RuleRelationResolver:
    """全 Rule 生成後に Rule 間 link 候補を推定する service。"""

    RELATION_PATTERNS: tuple[tuple[str, str, float, LinkStatus], ...] = (
        ("ただし", "exception_of", 0.62, "candidate"),
        ("上記", "refers_to", 0.52, "needs_review"),
        ("当該", "refers_to", 0.5, "needs_review"),
        ("同様", "same_as", 0.5, "needs_review"),
    )

    @staticmethod
    def _collect_concepts(links_by_rule_id: dict[str, list[Link]], rule_id: str) -> set[str]:
        return {
            link.to_id
            for link in links_by_rule_id.get(rule_id, [])
            if link.to_type == "concept"
        }

    @classmethod
    def _score_candidate(
        cls,
        *,
        base_confidence: float,
        distance: int,
        same_heading_path: bool,
        shared_concepts: set[str],
    ) -> float:
        confidence = base_confidence
        if distance == 1:
            confidence += 0.1
        elif distance == 2:
            confidence += 0.06
        elif distance == 3:
            confidence += 0.03
        else:
            confidence -= min(0.12, 0.02 * (distance - 3))
        if same_heading_path:
            confidence += 0.08
        if shared_concepts:
            confidence += min(0.12, 0.04 * len(shared_concepts))
        return max(0.0, min(0.95, confidence))

    def resolve(
        self,
        rules: list[Rule],
        fragments_by_rule_id: dict[str, AnalysisFragment],
        links_by_rule_id: dict[str, list[Link]],
    ) -> list[Link]:
        """照応・例外表現から Rule 間 relation の候補を作る。"""
        links: list[Link] = []
        for index, rule in enumerate(rules):
            if index == 0:
                continue
            fragment = fragments_by_rule_id.get(rule.rule_id)
            if fragment is None:
                continue
            rule_concepts = self._collect_concepts(links_by_rule_id, rule.rule_id)
            for marker, relation_role, base_confidence, status in self.RELATION_PATTERNS:
                if marker not in fragment.text:
                    continue
                candidate_links: list[Link] = []
                for candidate_index, candidate_rule in enumerate(rules[:index]):
                    candidate_fragment = fragments_by_rule_id.get(candidate_rule.rule_id)
                    if candidate_fragment is None:
                        continue
                    distance = index - candidate_index
                    same_heading_path = bool(fragment.heading_path) and (
                        fragment.heading_path == candidate_fragment.heading_path
                    )
                    shared_concepts = rule_concepts & self._collect_concepts(
                        links_by_rule_id, candidate_rule.rule_id
                    )
                    if distance > 3 and not same_heading_path and not shared_concepts:
                        continue
                    confidence = self._score_candidate(
                        base_confidence=base_confidence,
                        distance=distance,
                        same_heading_path=same_heading_path,
                        shared_concepts=shared_concepts,
                    )
                    candidate_links.append(
                        Link(
                            link_id=(
                                f"L-{rule.rule_id}-{relation_role.upper()}-"
                                f"{candidate_rule.rule_id}"
                            ),
                            from_type="rule",
                            from_id=rule.rule_id,
                            to_type="rule",
                            to_id=candidate_rule.rule_id,
                            role=relation_role,
                            confidence=confidence,
                            status=status,
                            source="heuristic",
                            evidence=[
                                f"surface:{marker}",
                                f"fragment:{fragment.fragment_id}",
                                f"distance:{distance}",
                                f"same_heading_path:{same_heading_path}",
                                *[
                                    f"shared_concept:{concept_id}"
                                    for concept_id in sorted(shared_concepts)
                                ],
                            ],
                        )
                    )
                links.extend(
                    sorted(
                        candidate_links,
                        key=lambda link: (-link.confidence, link.to_id),
                    )[:3]
                )
                break
        return links
