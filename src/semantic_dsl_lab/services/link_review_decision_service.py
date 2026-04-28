from semantic_dsl_lab.models.link import Link, LinkReviewDecision


class LinkReviewDecisionService:
    """候補 link に対する採用 / 却下を反映する service。"""

    def apply(self, links: list[Link], decision: LinkReviewDecision) -> Link:
        """link 一覧に decision を適用して更新後の link を返す。"""
        for link in links:
            if link.link_id != decision.link_id:
                continue
            if decision.decision == "approve":
                link.status = "confirmed"
                link.source = "review"
            elif decision.decision == "reject":
                link.status = "rejected"
                link.source = "review"
            if decision.reviewer_note:
                link.evidence = [*link.evidence, f"review_note:{decision.reviewer_note}"]
            return link
        raise ValueError(f"link not found: {decision.link_id}")
