from semantic_dsl_lab.models.ast import EventNode
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.link import Link
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.services.rule_relation_resolver import RuleRelationResolver


def test_rule_relation_resolver_emits_multiple_candidates_for_exception_rule() -> None:
    rules = [
        Rule(
            rule_id="R-001",
            source_ref="S1",
            source_text="ログイン失敗時はロックする。",
            ast=EventNode(op="EVENT", action="C_LOGIN", result="RESULT_FAILURE"),
        ),
        Rule(
            rule_id="R-002",
            source_ref="S1",
            source_text="管理者はアカウントを確認する。",
            ast=EventNode(op="EVENT", action="C_REVIEW", result="RESULT_SUCCESS"),
        ),
        Rule(
            rule_id="R-003",
            source_ref="S1",
            source_text="ただし管理者アカウントは対象外とする。",
            ast=EventNode(op="EVENT", action="C_LOGIN", result="RESULT_FAILURE"),
        ),
    ]
    fragments_by_rule_id = {
        "R-001": AnalysisFragment(
            fragment_id="AF-001",
            source_ref="S1",
            text="ログイン失敗時はロックする。",
            heading_path=["ログイン仕様"],
        ),
        "R-002": AnalysisFragment(
            fragment_id="AF-002",
            source_ref="S1",
            text="管理者はアカウントを確認する。",
            heading_path=["ログイン仕様"],
        ),
        "R-003": AnalysisFragment(
            fragment_id="AF-003",
            source_ref="S1",
            text="ただし管理者アカウントは対象外とする。",
            heading_path=["ログイン仕様"],
        ),
    }
    links_by_rule_id = {
        "R-001": [
            Link(
                link_id="L-R1-01",
                from_type="rule",
                from_id="R-001",
                to_type="concept",
                to_id="C_LOGIN",
                role="condition.event.action",
            )
        ],
        "R-002": [
            Link(
                link_id="L-R2-01",
                from_type="rule",
                from_id="R-002",
                to_type="concept",
                to_id="C_ACCOUNT",
                role="object",
            )
        ],
        "R-003": [
            Link(
                link_id="L-R3-01",
                from_type="rule",
                from_id="R-003",
                to_type="concept",
                to_id="C_ACCOUNT",
                role="target",
            )
        ],
    }

    links = RuleRelationResolver().resolve(rules, fragments_by_rule_id, links_by_rule_id)

    exception_candidates = [
        link for link in links if link.from_id == "R-003" and link.role == "exception_of"
    ]
    assert {link.to_id for link in exception_candidates} >= {"R-001", "R-002"}
    previous_rule_candidate = next(link for link in exception_candidates if link.to_id == "R-002")
    earlier_rule_candidate = next(link for link in exception_candidates if link.to_id == "R-001")
    assert previous_rule_candidate.status == "candidate"
    assert previous_rule_candidate.confidence > earlier_rule_candidate.confidence
    assert all(link.confidence > 0.0 for link in exception_candidates)
