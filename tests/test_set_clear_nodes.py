from semantic_dsl_lab.models.ast import AstNodeProvenance, ClearNode, SetNode
from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment, Span
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.services.dsl_renderer_service import DslRendererService
from semantic_dsl_lab.services.link_service import LinkService
from semantic_dsl_lab.services.regeneration_service import RegenerationService


def test_set_and_clear_nodes_have_downstream_support() -> None:
    provenance = AstNodeProvenance(
        source_fragment_id="AF-001",
        source_block_id="B-001",
        span=Span(start=0, end=10),
        evidence_refs=["dictionary:最終ログイン日時->C_LAST_LOGIN_AT"],
    )
    set_node = SetNode(
        op="SET",
        provenance=provenance,
        actor="C_SYSTEM",
        attribute="C_LAST_LOGIN_AT",
        target="C_ACCOUNT",
    )
    clear_node = ClearNode(
        op="CLEAR",
        provenance=provenance,
        actor="C_SYSTEM",
        attribute="C_LAST_LOGIN_AT",
        target="C_ACCOUNT",
    )

    renderer = DslRendererService()
    regenerator = RegenerationService()

    assert renderer.render(set_node) == "SET(C_SYSTEM, C_LAST_LOGIN_AT, C_ACCOUNT)"
    assert renderer.render(clear_node) == "CLEAR(C_SYSTEM, C_LAST_LOGIN_AT, C_ACCOUNT)"
    assert regenerator.regenerate(set_node).endswith("設定しなければならない。")
    assert regenerator.regenerate(clear_node).endswith("解除しなければならない。")


def test_set_and_clear_nodes_can_build_links() -> None:
    provenance = AstNodeProvenance(
        source_fragment_id="AF-001",
        source_block_id="B-001",
        span=Span(start=0, end=10),
        evidence_refs=["dictionary:最終ログイン日時->C_LAST_LOGIN_AT"],
    )
    fragment = AnalysisFragment(
        fragment_id="AF-001",
        source_ref="S1",
        text="属性を設定する。",
        raw_fragment_ids=["F-001"],
        source_block_ids=["B-001"],
    )
    raw_fragment = RawFragment(
        fragment_id="F-001",
        source_ref="S1",
        text="属性を設定する。",
        span=Span(start=0, end=10),
        document_profile_id="DP-001",
        base_profile_version="BP-001",
        source_block_id="B-001",
        sequence=1,
    )
    candidate_graph = CandidateGraph(
        graph_id="CG-AF-001",
        fragment_id="AF-001",
        text="属性を設定する。",
    )

    set_rule = Rule(
        rule_id="R-001",
        source_ref="S1",
        source_text="属性を設定する。",
        fragment_id="AF-001",
        ast=SetNode(
            op="SET",
            provenance=provenance,
            actor="C_SYSTEM",
            attribute="C_LAST_LOGIN_AT",
            target="C_ACCOUNT",
        ),
    )
    clear_rule = Rule(
        rule_id="R-002",
        source_ref="S1",
        source_text="属性を解除する。",
        fragment_id="AF-001",
        ast=ClearNode(
            op="CLEAR",
            provenance=provenance,
            actor="C_SYSTEM",
            attribute="C_LAST_LOGIN_AT",
            target="C_ACCOUNT",
        ),
    )

    set_links = LinkService().build(set_rule, fragment, [raw_fragment], candidate_graph)
    clear_links = LinkService().build(clear_rule, fragment, [raw_fragment], candidate_graph)

    for links in (set_links, clear_links):
        assert any(link.to_type == "concept" and link.to_id == "C_SYSTEM" for link in links)
        assert any(link.to_type == "concept" and link.to_id == "C_LAST_LOGIN_AT" for link in links)
        assert any(link.to_type == "concept" and link.to_id == "C_ACCOUNT" for link in links)
