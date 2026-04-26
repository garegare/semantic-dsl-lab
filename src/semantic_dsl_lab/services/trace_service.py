from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.template import TemplateMatchResult
from semantic_dsl_lab.models.trace import ConceptMatch, ConfidenceBreakdown, ParseTrace


class TraceService:
    """抽出過程の根拠を ParseTrace にまとめる service。"""

    def create(
        self,
        rule_id: str,
        candidate_graph: CandidateGraph,
        match_result: TemplateMatchResult,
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
            template_id=match_result.template_id,
            concept_matches=matches,
            decision_log=[
                "candidate graph built",
                *[
                    f"candidate:{candidate.template_id}:matched={candidate.matched}:score={candidate.score:.2f}"
                    for candidate in match_result.candidate_scores
                ],
                *[
                    f"candidate_missing:{candidate.template_id}:{message}"
                    for candidate in match_result.candidate_scores
                    for message in candidate.missing_requirements
                ],
                *match_result.reasons,
                *[f"binding:{binding.name}={binding.value}" for binding in match_result.bindings],
                "template matched" if match_result.matched else "template missing",
            ],
            confidence_breakdown=breakdown,
        )
