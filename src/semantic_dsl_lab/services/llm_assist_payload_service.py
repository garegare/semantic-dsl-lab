from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.queue_handling import LlmAssistPayload, QueueHandlingPlan


class LlmAssistPayloadService:
    """LLM 補助へ渡す最小 payload を生成する service。"""

    def build_payloads(
        self,
        plans: list[QueueHandlingPlan],
        analysis_fragments: list[AnalysisFragment],
        candidate_slots_by_fragment_id: dict[str, list[str]],
    ) -> list[LlmAssistPayload]:
        fragments_by_id = {
            fragment.fragment_id: fragment for fragment in analysis_fragments
        }
        ordered_ids = [fragment.fragment_id for fragment in analysis_fragments]
        order_index = {fragment_id: index for index, fragment_id in enumerate(ordered_ids)}
        payloads: list[LlmAssistPayload] = []

        for plan in plans:
            if not plan.llm_allowed:
                continue
            fragment = fragments_by_id.get(plan.analysis_fragment_id)
            if fragment is None:
                continue
            current_index = order_index.get(fragment.fragment_id)
            previous_fragment_text = None
            next_fragment_text = None
            if current_index is not None and current_index > 0:
                previous_fragment_text = analysis_fragments[current_index - 1].text
            if current_index is not None and current_index + 1 < len(analysis_fragments):
                next_fragment_text = analysis_fragments[current_index + 1].text

            candidate_slots = candidate_slots_by_fragment_id.get(fragment.fragment_id, [])[:8]
            payloads.append(
                LlmAssistPayload(
                    queue_id=plan.queue_id,
                    analysis_fragment_id=plan.analysis_fragment_id,
                    source_text=plan.source_text,
                    heading_path=fragment.heading_path,
                    previous_fragment_text=previous_fragment_text,
                    next_fragment_text=next_fragment_text,
                    error_labels=list(plan.reasons),
                    candidate_slots=candidate_slots,
                    question=self._build_question(plan),
                )
            )
        return payloads

    @staticmethod
    def _build_question(plan: QueueHandlingPlan) -> str:
        labels = ", ".join(plan.reasons) if plan.reasons else "unknown_reason"
        return (
            "Given only this fragment-local context, suggest the smallest next step for "
            f"{plan.handling}. Focus on error labels: {labels}."
        )
