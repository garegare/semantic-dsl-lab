from semantic_dsl_lab.models.review import ReviewItem
from semantic_dsl_lab.models.rule import Rule


class ReviewService:
    """Rule を ReviewItem へ変換する service。"""

    def create(self, rule: Rule) -> ReviewItem:
        """Rule から review 画面用の項目を作る。"""
        return ReviewItem(
            review_id=f"REV-{rule.rule_id}",
            rule_id=rule.rule_id,
            source_text=rule.source_text,
            generated_text=rule.generated_text,
            confidence=rule.confidence,
            unresolved=rule.unresolved,
        )
