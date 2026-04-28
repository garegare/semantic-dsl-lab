from semantic_dsl_lab.models.queue_handling import QueueHandlingPlan
from semantic_dsl_lab.models.review import QueueItem
from semantic_dsl_lab.services.queue_policy_service import QueuePolicyService


class QueuePlannerService:
    """fallback / review queue から次処理計画を生成する service。"""

    def __init__(self, policy_service: QueuePolicyService | None = None) -> None:
        self.policy_service = policy_service or QueuePolicyService()

    def create_plan(self, item: QueueItem) -> QueueHandlingPlan:
        policies = [
            policy
            for reason in item.reasons
            for policy in self.policy_service.lookup(reason)
        ]
        deduped_policies = list(
            {
                (policy.error_label, policy.handling): policy
                for policy in policies
            }.values()
        )
        handling = self.policy_service.select_primary_handling(deduped_policies)
        llm_allowed = any(policy.llm_allowed for policy in deduped_policies)
        requires_human_approval = any(
            policy.requires_human_approval for policy in deduped_policies
        )
        summary_parts = [
            f"{item.queue_type} queue item {item.queue_id} is routed to {handling}",
            f"reasons={', '.join(item.reasons) if item.reasons else '-'}",
        ]
        if llm_allowed:
            summary_parts.append("LLM assist is limited to fragment-local context only")
        return QueueHandlingPlan(
            queue_id=item.queue_id,
            queue_type=item.queue_type,
            analysis_fragment_id=item.analysis_fragment_id,
            source_text=item.source_text,
            handling=handling,
            reasons=list(item.reasons),
            policies=deduped_policies,
            llm_allowed=llm_allowed,
            requires_human_approval=requires_human_approval,
            summary="; ".join(summary_parts),
        )

    def create_plans(
        self,
        fallback_queue: list[QueueItem],
        review_queue: list[QueueItem],
    ) -> list[QueueHandlingPlan]:
        return [self.create_plan(item) for item in [*fallback_queue, *review_queue]]

    @staticmethod
    def summarize_by_handling(plans: list[QueueHandlingPlan]) -> dict[str, int]:
        summary: dict[str, int] = {}
        for plan in plans:
            summary[plan.handling] = summary.get(plan.handling, 0) + 1
        return summary
