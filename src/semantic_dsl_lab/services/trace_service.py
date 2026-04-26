from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.trace import ConceptMatch, ConfidenceBreakdown, ParseTrace


class TraceService:
    """抽出過程の根拠を ParseTrace にまとめる service。"""

    def create(
        self,
        rule_id: str,
        candidate_graph: CandidateGraph,
        template_id: str | None,
        breakdown: ConfidenceBreakdown,
    ) -> ParseTrace:
        """候補抽出から template 選択までの根拠を trace として残す。"""
        matches = [
            ConceptMatch(
                surface=node.surface,
                concept_id=node.concept_id,
                result_id=node.result_id,
                score=max((e.score for e in node.evidences), default=0.0),
            )
            for node in candidate_graph.nodes
        ]
        # trace は誤解析時の見返し用なので、最小でも template と confidence は残す。
        return ParseTrace(
            trace_id=f"PT-{rule_id}",
            rule_id=rule_id,
            fragment_ids=[candidate_graph.fragment_id],
            template_id=template_id,
            concept_matches=matches,
            decision_log=["candidate graph built", "template matched" if template_id else "template missing"],
            confidence_breakdown=breakdown,
        )
