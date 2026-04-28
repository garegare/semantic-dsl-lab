from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.services.parse_service import ParseService


def _fragment(text: str) -> AnalysisFragment:
    return AnalysisFragment(
        fragment_id="AF-001",
        source_ref="S1",
        text=text,
        raw_fragment_ids=["F-001"],
        source_block_ids=["B-001"],
    )


def test_parse_service_heuristic_extracts_tokens_and_predicates() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("token を共有しないでください。")
    )

    assert result.backend == "heuristic"
    assert [token.surface for token in result.tokens] == [
        "token",
        "を",
        "共有しないでください",
        "。",
    ]
    assert result.tokens[0].lemma == "token"
    assert result.tokens[2].lemma == "共有"
    assert result.tokens[2].pos == "verb"
    assert "negative" in result.tokens[2].features


def test_parse_service_heuristic_marks_conditional_predicate_features() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("漏えいした場合は secret を取り消してください。")
    )

    assert [token.surface for token in result.tokens] == [
        "漏えいした場合",
        "は",
        "secret",
        "を",
        "取り消してください",
        "。",
    ]
    assert result.tokens[0].lemma == "漏えい"
    assert result.tokens[0].pos == "verb"
    assert {"past", "conditional"} <= set(result.tokens[0].features)
    assert result.tokens[4].lemma == "取り消"
    assert result.tokens[4].pos == "verb"
