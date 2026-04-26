from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.trace import ConfidenceBreakdown


class ConfidenceService:
    """抽出結果の confidence を計算する service。"""

    def evaluate(
        self,
        candidate_graph: CandidateGraph,
        has_template: bool,
        unresolved: list[str],
    ) -> tuple[float, ConfidenceBreakdown]:
        """README の初期ルールに沿って confidence を計算する。"""
        split = 0.30
        parse = 0.20
        concept = 0.20 if candidate_graph.nodes else 0.0
        template = 0.20 if has_template else 0.0
        clean = 0.10 if not unresolved else 0.0
        # 内訳も残して、どこが弱いかを後で見返せるようにする。
        total = split + parse + concept + template + clean
        return total, ConfidenceBreakdown(
            split_confidence=split,
            parse_confidence=parse,
            concept_confidence=concept,
            template_confidence=template,
        )
