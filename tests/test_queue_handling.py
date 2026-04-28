from semantic_dsl_lab.models.fragment import AnalysisFragment, ContextWindow
from semantic_dsl_lab.models.queue_handling import QueueHandlingPlan
from semantic_dsl_lab.models.review import QueueItem
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.services.llm_assist_payload_service import LlmAssistPayloadService
from semantic_dsl_lab.services.queue_planner_service import QueuePlannerService
from semantic_dsl_lab.services.queue_policy_service import QueuePolicyService


def test_queue_policy_service_classifies_known_labels_and_prefix_match() -> None:
    service = QueuePolicyService()

    ast_failed = service.lookup("ast_build_failed")
    missing_binding = service.lookup("missing_binding:actor")
    experimental = service.lookup("experimental_table_template")

    assert any(policy.handling == "llm_assist" for policy in ast_failed)
    assert any(policy.llm_allowed for policy in ast_failed)
    assert any(policy.handling == "llm_assist" for policy in missing_binding)
    assert any(policy.handling == "template_improvement" for policy in missing_binding)
    assert any(policy.handling == "human_review" for policy in experimental)


def test_queue_policy_service_routes_unknown_label_to_human_review() -> None:
    service = QueuePolicyService()

    policies = service.lookup("totally_unknown_label")

    assert len(policies) == 1
    assert policies[0].handling == "human_review"
    assert policies[0].llm_allowed is False


def test_queue_planner_service_creates_plans_for_fallback_and_review_queues() -> None:
    planner = QueuePlannerService()
    fallback_queue = [
        QueueItem(
            queue_id="FQ-001",
            queue_type="fallback",
            analysis_fragment_id="AF-001",
            source_text="不明な文です。",
            reasons=["ast_build_failed", "missing_binding:actor"],
        )
    ]
    review_queue = [
        QueueItem(
            queue_id="RQ-001",
            queue_type="review",
            analysis_fragment_id="AF-002",
            source_text="5",
            reasons=["experimental_table_template"],
            review_id="RV-001",
        )
    ]

    plans = planner.create_plans(fallback_queue, review_queue)

    assert [plan.queue_id for plan in plans] == ["FQ-001", "RQ-001"]
    assert plans[0].handling == "template_improvement"
    assert plans[0].llm_allowed is True
    assert plans[1].handling == "human_review"
    assert planner.summarize_by_handling(plans) == {
        "template_improvement": 1,
        "human_review": 1,
    }


def test_llm_assist_payload_service_only_builds_payloads_for_llm_allowed_plans() -> None:
    service = LlmAssistPayloadService()
    plans = [
        QueueHandlingPlan(
            queue_id="FQ-001",
            queue_type="fallback",
            analysis_fragment_id="AF-002",
            source_text="target text",
            handling="llm_assist",
            reasons=["ast_build_failed"],
            llm_allowed=True,
            summary="fragment-local only",
        ),
        QueueHandlingPlan(
            queue_id="RQ-001",
            queue_type="review",
            analysis_fragment_id="AF-003",
            source_text="next text",
            handling="human_review",
            reasons=["experimental_table_template"],
            llm_allowed=False,
            summary="human only",
        ),
    ]
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-001",
            source_ref="S1",
            text="previous text",
            heading_path=["ログイン仕様"],
            source_block_ids=["B-001"],
            raw_fragment_ids=["F-001"],
            context_window=ContextWindow(next_fragment_id="AF-002"),
        ),
        AnalysisFragment(
            fragment_id="AF-002",
            source_ref="S1",
            text="target text",
            heading_path=["ログイン仕様"],
            source_block_ids=["B-002"],
            raw_fragment_ids=["F-002"],
            context_window=ContextWindow(prev_fragment_id="AF-001", next_fragment_id="AF-003"),
        ),
        AnalysisFragment(
            fragment_id="AF-003",
            source_ref="S1",
            text="next text",
            heading_path=["ログイン仕様"],
            source_block_ids=["B-003"],
            raw_fragment_ids=["F-003"],
            context_window=ContextWindow(prev_fragment_id="AF-002"),
        ),
    ]

    payloads = service.build_payloads(
        plans=plans,
        analysis_fragments=analysis_fragments,
        candidate_slots_by_fragment_id={
            "AF-002": ["event_action", "event_result", "actor", "action", "object"]
        },
    )

    assert len(payloads) == 1
    assert payloads[0].queue_id == "FQ-001"
    assert payloads[0].previous_fragment_text == "previous text"
    assert payloads[0].next_fragment_text == "next text"
    assert payloads[0].candidate_slots == [
        "event_action",
        "event_result",
        "actor",
        "action",
        "object",
    ]
    serialized = payloads[0].model_dump_json()
    assert "document全体" not in serialized
    assert "AF-001" not in serialized


def test_pipeline_returns_queue_handling_plans() -> None:
    pipeline = ExtractionPipeline()
    result = pipeline.extract(
        source_ref="S1",
        source_text="ただし管理者アカウントはロック対象外とする。不明な文です。",
    )

    assert len(result.queue_handling_plans) == len(result.fallback_queue) + len(result.review_queue)
    assert any(plan.queue_id.startswith("FQ-") for plan in result.queue_handling_plans)
    assert any(plan.queue_id.startswith("RQ-") for plan in result.queue_handling_plans)
    assert any(
        plan.llm_allowed
        for plan in result.queue_handling_plans
        if "ast_build_failed" in plan.reasons
    )


def test_pipeline_returns_llm_assist_payloads_only_for_llm_allowed_plans() -> None:
    pipeline = ExtractionPipeline()
    source_text = (
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
        "ただし管理者アカウントはロック対象外とする。"
        "不明な文です。"
    )
    result = pipeline.extract(
        source_ref="S1",
        source_text=source_text,
    )

    assert hasattr(result, "llm_assist_payloads")
    assert result.llm_assist_payloads

    payload_queue_ids = {payload.queue_id for payload in result.llm_assist_payloads}
    llm_allowed_queue_ids = {
        plan.queue_id for plan in result.queue_handling_plans if plan.llm_allowed
    }
    blocked_queue_ids = {
        plan.queue_id for plan in result.queue_handling_plans if not plan.llm_allowed
    }

    assert payload_queue_ids <= llm_allowed_queue_ids
    assert payload_queue_ids.isdisjoint(blocked_queue_ids)
    assert any(payload.queue_id.startswith("FQ-") for payload in result.llm_assist_payloads)

    payload = result.llm_assist_payloads[0]
    serialized = payload.model_dump_json()
    assert source_text not in serialized
    assert "queue_handling_plans" not in serialized

    assert payload.previous_fragment_text is None or isinstance(
        payload.previous_fragment_text, str
    )
    assert payload.next_fragment_text is None or isinstance(payload.next_fragment_text, str)
    assert len(payload.candidate_slots) <= 8
    assert payload.candidate_slots
