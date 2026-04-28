from semantic_dsl_lab.models.link import Link, LinkReviewDecision
from semantic_dsl_lab.models.review import ReviewItem
from semantic_dsl_lab.services.link_query_service import LinkQueryService
from semantic_dsl_lab.services.link_review_decision_service import (
    LinkReviewDecisionService,
)
from semantic_dsl_lab.services.link_review_service import LinkReviewService


def _build_links() -> list[Link]:
    return [
        Link(
            link_id="L-R-001-01",
            from_type="rule",
            from_id="R-001",
            to_type="analysis_fragment",
            to_id="AF-001",
            role="derived_from",
        ),
        Link(
            link_id="L-R-001-02",
            from_type="rule",
            from_id="R-001",
            to_type="raw_fragment",
            to_id="F-001",
            role="source_fragment",
        ),
        Link(
            link_id="L-R-001-03",
            from_type="rule",
            from_id="R-001",
            to_type="document_block",
            to_id="B-001",
            role="source_block",
        ),
        Link(
            link_id="L-R-001-04",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_LOGIN",
            role="condition.event.action",
        ),
        Link(
            link_id="L-R-001-05",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_ACCOUNT",
            role="object",
        ),
        Link(
            link_id="L-R-001-06",
            from_type="rule",
            from_id="R-001",
            to_type="concept",
            to_id="C_LOCK",
            role="action",
        ),
        Link(
            link_id="L-R-002-01",
            from_type="rule",
            from_id="R-002",
            to_type="concept",
            to_id="C_LOGIN",
            role="condition.event.action",
        ),
        Link(
            link_id="L-R-002-EXCEPTION_OF-R-001",
            from_type="rule",
            from_id="R-002",
            to_type="rule",
            to_id="R-001",
            role="exception_of",
            confidence=0.72,
            status="candidate",
            source="heuristic",
            evidence=["surface:ただし"],
        ),
        Link(
            link_id="L-R-002-REFERS_TO-R-003",
            from_type="rule",
            from_id="R-002",
            to_type="rule",
            to_id="R-003",
            role="refers_to",
            confidence=0.58,
            status="needs_review",
            source="heuristic",
            evidence=["surface:上記"],
        ),
        Link(
            link_id="L-R-003-SAME_AS-R-001",
            from_type="rule",
            from_id="R-003",
            to_type="rule",
            to_id="R-001",
            role="same_as",
            confidence=0.81,
            status="confirmed",
            source="review",
            evidence=["review_note:confirmed by reviewer"],
        ),
    ]


def test_link_review_service_creates_items_from_candidate_links() -> None:
    links = _build_links()

    items = LinkReviewService().create_items(links)

    assert {item.link_id for item in items} == {
        "L-R-002-EXCEPTION_OF-R-001",
        "L-R-002-REFERS_TO-R-003",
    }
    assert all(item.review_status == "pending" for item in items)
    assert items[0].summary.startswith("R-002 candidate exception_of R-001 confidence=")


def test_link_review_service_skips_confirmed_links() -> None:
    items = LinkReviewService().create_items(_build_links())

    assert "L-R-003-SAME_AS-R-001" not in {item.link_id for item in items}


def test_link_review_decision_service_approves_candidate_link() -> None:
    links = _build_links()

    updated = LinkReviewDecisionService().apply(
        links,
        LinkReviewDecision(
            link_id="L-R-002-EXCEPTION_OF-R-001",
            decision="approve",
            reviewer_note="exception confirmed",
        ),
    )

    assert updated.status == "confirmed"
    assert updated.source == "review"
    assert "review_note:exception confirmed" in updated.evidence


def test_link_review_decision_service_rejects_candidate_link() -> None:
    links = _build_links()

    updated = LinkReviewDecisionService().apply(
        links,
        LinkReviewDecision(
            link_id="L-R-002-REFERS_TO-R-003",
            decision="reject",
            reviewer_note="wrong antecedent",
        ),
    )

    assert updated.status == "rejected"
    assert updated.source == "review"
    assert "review_note:wrong antecedent" in updated.evidence


def test_link_query_service_finds_rules_by_concept() -> None:
    matches = LinkQueryService().find_rules_by_concept("C_LOGIN", _build_links())

    assert {link.from_id for link in matches} == {"R-001", "R-002"}


def test_link_query_service_finds_source_refs_by_rule() -> None:
    matches = LinkQueryService().find_source_refs_by_rule("R-001", _build_links())

    assert {(link.to_type, link.to_id) for link in matches} == {
        ("analysis_fragment", "AF-001"),
        ("raw_fragment", "F-001"),
        ("document_block", "B-001"),
    }


def test_link_query_service_finds_related_rule_candidates() -> None:
    matches = LinkQueryService().find_related_rules(
        "R-002",
        _build_links(),
        include_candidates=True,
    )

    assert {(link.role, link.to_id) for link in matches} == {
        ("exception_of", "R-001"),
        ("refers_to", "R-003"),
    }


def test_link_query_service_finds_concepts_by_rule() -> None:
    matches = LinkQueryService().find_concepts_by_rule("R-001", _build_links())

    assert {(link.role, link.to_id) for link in matches} == {
        ("condition.event.action", "C_LOGIN"),
        ("object", "C_ACCOUNT"),
        ("action", "C_LOCK"),
    }


def test_review_item_can_reference_related_link_reviews() -> None:
    link_review_items = LinkReviewService().create_items(_build_links())
    review_item = ReviewItem(
        review_id="REV-R-002",
        rule_id="R-002",
        source_text="ただし管理者アカウントは対象外とする。",
        generated_text="管理者アカウントは対象外とする。",
        confidence=0.72,
        related_link_review_ids=[link_review_items[0].review_id],
    )

    assert review_item.related_link_review_ids == [link_review_items[0].review_id]
