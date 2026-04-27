from semantic_dsl_lab.models.ast import (
    AstNodeProvenance,
    EventNode,
    MayNode,
    WhenNode,
)
from semantic_dsl_lab.models.candidate_graph import (
    CandidateEvidence,
    CandidateGraph,
    CandidateNode,
    ResolvedSlot,
)
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment, Span
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.services.link_service import LinkService


def test_link_service_separates_table_header_and_context_links() -> None:
    rule = Rule(
        rule_id="R-001",
        source_ref="S1",
        source_text="ログインできる。",
        fragment_id="AF-001",
        ast=WhenNode(
            op="WHEN",
            provenance=AstNodeProvenance(
                source_fragment_id="AF-001",
                source_block_id="B-001",
                span=Span(start=0, end=8),
            ),
            condition=EventNode(
                op="EVENT",
                provenance=AstNodeProvenance(
                    source_fragment_id="AF-001",
                    source_block_id="B-001",
                    span=Span(start=0, end=4),
                    evidence_refs=["dictionary:ログイン->C_LOGIN"],
                ),
                action="C_LOGIN",
                result="RESULT_SUCCESS",
            ),
            rule=MayNode(
                op="MAY",
                provenance=AstNodeProvenance(
                    source_fragment_id="AF-001",
                    source_block_id="B-001",
                    span=Span(start=0, end=8),
                    evidence_refs=["dictionary:管理者->C_ADMIN"],
                ),
                actor="C_ADMIN",
                action="C_UNLOCK",
                object="C_ACCOUNT",
            ),
        ),
    )
    fragment = AnalysisFragment(
        fragment_id="AF-001",
        source_ref="S1",
        text="ログインできる。",
        raw_fragment_ids=["F-001"],
        source_block_ids=["B-001"],
        heading_path=["監査設定"],
    )
    raw_fragment = RawFragment(
        fragment_id="F-001",
        source_ref="S1",
        text="ログインできる。",
        span=Span(start=0, end=8),
        document_profile_id="DP-001",
        base_profile_version="BP-001",
        source_block_id="B-001",
        sequence=1,
    )
    candidate_graph = CandidateGraph(
        graph_id="CG-AF-001",
        fragment_id="AF-001",
        text="ログインできる。",
        nodes=[
            CandidateNode(
                node_id="N-001",
                role="context",
                surface="監査設定",
                evidences=[
                    CandidateEvidence(
                        source="heading_context",
                        detail="監査設定",
                        score=0.55,
                        source_block_id="B-001",
                        source_fragment_id="AF-001",
                        evidence_type="heading_context",
                    )
                ],
            )
        ],
        resolved_slots=[
            ResolvedSlot(
                name="table_header",
                value="条件",
                source="table_header",
                score=0.8,
                evidence_refs=["table_header:条件"],
            )
        ],
    )

    links = LinkService().build(rule, fragment, [raw_fragment], candidate_graph)

    assert any(
        link.to_type == "table_header"
        and link.to_id == "条件"
        and link.role == "table_header"
        for link in links
    )
    assert any(
        link.to_type == "context"
        and link.to_id == "監査設定"
        and link.role == "heading_context"
        for link in links
    )
    assert not any(
        link.to_type == "concept" and link.to_id in {"条件", "監査設定"}
        for link in links
    )

