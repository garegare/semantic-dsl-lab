from semantic_dsl_lab.models.ast import EventNode
from semantic_dsl_lab.models.rule import Rule


def test_rule_accepts_ast_node() -> None:
    event = EventNode(op="EVENT", action="C_LOGIN", result="RESULT_FAILURE")
    rule = Rule(rule_id="R-001", source_ref="S1", source_text="text", ast=event)
    assert rule.ast.op == "EVENT"
