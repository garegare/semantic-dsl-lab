from semantic_dsl_lab.models.link import Link, LinkReviewItem
from semantic_dsl_lab.services.link_service import LinkService


class LinkReviewService:
    """候補 link から review 用の項目を組み立てる service。"""

    REVIEWABLE_STATUSES = {"candidate", "needs_review"}

    def create_items(self, links: list[Link]) -> list[LinkReviewItem]:
        """candidate / needs_review link を review 項目へ変換する。"""
        review_items: list[LinkReviewItem] = []
        for index, link in enumerate(
            [
                candidate
                for candidate in links
                if candidate.status in self.REVIEWABLE_STATUSES
            ],
            start=1,
        ):
            review_items.append(
                LinkReviewItem(
                    review_id=f"LR-{index:03d}",
                    link_id=link.link_id,
                    from_type=link.from_type,
                    from_id=link.from_id,
                    to_type=link.to_type,
                    to_id=link.to_id,
                    role=link.role,
                    confidence=link.confidence,
                    status=link.status,
                    source=link.source,
                    evidence=link.evidence,
                    summary=LinkService.summarize(link),
                )
            )
        return review_items
