from semantic_dsl_lab.models.link import Link


class LinkQueryService:
    """採用済み link を起点に関連情報を引く service。"""

    ACTIVE_CANDIDATE_STATUSES = {"candidate", "needs_review"}

    def _matches_status(self, link: Link, include_candidates: bool) -> bool:
        if link.status == "confirmed":
            return True
        return include_candidates and link.status in self.ACTIVE_CANDIDATE_STATUSES

    def find_rules_by_concept(
        self,
        concept_id: str,
        links: list[Link],
        *,
        include_candidates: bool = False,
    ) -> list[Link]:
        """concept に紐づく rule -> concept link を返す。"""
        return [
            link
            for link in links
            if link.to_type == "concept"
            and link.to_id == concept_id
            and self._matches_status(link, include_candidates)
        ]

    def find_source_refs_by_rule(self, rule_id: str, links: list[Link]) -> list[Link]:
        """rule の元 fragment / block 参照を返す。"""
        source_ref_types = {"analysis_fragment", "raw_fragment", "document_block"}
        return [
            link
            for link in links
            if link.from_id == rule_id
            and link.to_type in source_ref_types
            and link.status == "confirmed"
        ]

    def find_related_rules(
        self,
        rule_id: str,
        links: list[Link],
        *,
        include_candidates: bool = True,
    ) -> list[Link]:
        """rule 間 relation link を返す。"""
        return [
            link
            for link in links
            if link.from_id == rule_id
            and link.to_type == "rule"
            and self._matches_status(link, include_candidates)
        ]

    def find_concepts_by_rule(
        self,
        rule_id: str,
        links: list[Link],
        *,
        include_candidates: bool = False,
    ) -> list[Link]:
        """rule に紐づく concept link を返す。"""
        return [
            link
            for link in links
            if link.from_id == rule_id
            and link.to_type == "concept"
            and self._matches_status(link, include_candidates)
        ]
