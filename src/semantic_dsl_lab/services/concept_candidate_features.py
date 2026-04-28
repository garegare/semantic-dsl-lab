import re

from semantic_dsl_lab.models.bootstrap import ConceptRole
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.parse import ParsedToken


class ConceptCandidateFeatures:
    """concept candidate 向けの role / heading / score 補助。"""

    @staticmethod
    def normalize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @staticmethod
    def has_following_predicate(next_tokens: list[ParsedToken]) -> bool:
        return any(token.pos in {"verb", "auxiliary"} for token in next_tokens)

    @classmethod
    def infer_roles(
        cls,
        token: ParsedToken,
        particle_after: str | None,
        next_tokens: list[ParsedToken],
    ) -> tuple[ConceptRole, ...]:
        if token.pos not in {"noun", "proper_noun"}:
            return ()
        if particle_after == "を":
            return ("object",)
        if particle_after in {"に", "へ", "と"}:
            return ("target",)
        if particle_after == "が":
            if any("conditional" in next_token.features for next_token in next_tokens):
                return ("event_source",)
            if cls.has_following_predicate(next_tokens):
                return ("actor",)
        if particle_after == "は":
            if any("conditional" in next_token.features for next_token in next_tokens):
                return ("event_source",)
            if cls.has_following_predicate(next_tokens):
                return ("topic", "actor")
            return ("topic",)
        if particle_after in {"で", "から"} and any(
            "conditional" in next_token.features for next_token in next_tokens
        ):
            return ("event_source",)
        return ()

    @classmethod
    def heading_paths_for_match(
        cls,
        fragment: AnalysisFragment,
        surface: str,
        evidence_surface: str,
    ) -> list[list[str]]:
        if not fragment.heading_path:
            return []
        normalized_candidates = {
            cls.normalize_surface(surface),
            cls.normalize_surface(evidence_surface),
        }
        for heading in fragment.heading_path:
            normalized_heading = cls.normalize_surface(heading)
            if any(
                candidate and (candidate in normalized_heading or normalized_heading in candidate)
                for candidate in normalized_candidates
            ):
                return [list(fragment.heading_path)]
        return []

    @staticmethod
    def score_record(
        *,
        suggested_type: str,
        surface: str,
        aliases: list[str],
        evidence_count: int,
        occurrence_count: int,
        heading_path_count: int,
        roles: list[ConceptRole],
        first_fragment_index: int | None,
    ) -> float:
        score = 0.28
        score += min(0.08 * occurrence_count, 0.24)
        if heading_path_count:
            score += 0.08
        if first_fragment_index == 0:
            score += 0.04
        if roles:
            score += 0.04
            if len(roles) == 1:
                score += 0.03
        if suggested_type in {"action", "event"} and any(alias != surface for alias in aliases):
            score += 0.06
        if evidence_count >= 2:
            score += 0.04
        return min(score, 0.88)
