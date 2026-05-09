import re

from semantic_dsl_lab.models.bootstrap import ConceptRole
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.parse import ParsedToken


class ConceptCandidateFeatures:
    """concept candidate 向けの role / heading / score 補助。"""

    TOOL_PREDICATES = {"使う", "使用する", "利用する", "用いる"}
    SUSPICIOUS_GENERIC_SURFACES = {"使用", "利用", "詳細"}
    PRIORITY_DOWN_WARNING_LABELS = {
        "reference_derived_candidate": 20,
        "generic_function_word": 18,
        "generic_context_word": 14,
        "profile_context_term": 14,
        "profile_suppressed_term": 24,
        "profile_manual_term": 8,
        "subspan_candidate": 12,
        "granularity_candidate": 12,
        "heading_sentence_candidate": 18,
        "section_title_candidate": 12,
        "long_heading_candidate": 18,
        "long_phrase_candidate": 10,
        "weak_context_word": 10,
        "weak_standalone_candidate": 16,
        "broken_chunk_candidate": 30,
        "function_word_candidate": 24,
        "inflection_tail_candidate": 24,
        "discourse_marker_candidate": 22,
    }
    HEADING_ACTION_NOUNS = {
        "保護",
        "管理",
        "共有",
        "保存",
        "記録",
        "設定",
        "更新",
        "監査",
        "認証",
        "暗号化",
        "作成",
        "検査",
    }
    STRONG_REVIEW_ROLES = {
        "actor",
        "object",
        "target",
        "source",
        "destination",
        "event_source",
        "result",
    }
    WEAK_CONTEXT_PRIORITY_CAP = 48
    WEAK_CONTEXT_STANDALONE_PRIORITY_CAP = 40
    GENERIC_CONTEXT_PRIORITY_CAP = 36
    PROFILE_CONTEXT_PRIORITY_CAP = 28
    PROFILE_SUPPRESSED_PRIORITY_CAP = 16
    SUBSPAN_PRIORITY_CAP = 50
    GRANULARITY_PRIORITY_CAP = 58
    WEAK_PARTIAL_PRIORITY_CAP = 38

    @staticmethod
    def normalize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @staticmethod
    def has_following_predicate(next_tokens: list[ParsedToken]) -> bool:
        return any(token.pos in {"verb", "auxiliary"} for token in next_tokens)

    @classmethod
    def next_predicate_lemma(cls, next_tokens: list[ParsedToken]) -> str | None:
        for token in next_tokens:
            if token.pos not in {"verb", "auxiliary"}:
                continue
            if token.lemma:
                return token.lemma
            if token.surface:
                return token.surface
        return None

    @classmethod
    def infer_roles(
        cls,
        token: ParsedToken,
        particle_after: str | None,
        next_tokens: list[ParsedToken],
    ) -> tuple[ConceptRole, ...]:
        if token.pos not in {"noun", "proper_noun"}:
            return ()
        next_predicate = cls.next_predicate_lemma(next_tokens)
        if particle_after == "を":
            if next_predicate in cls.TOOL_PREDICATES:
                return ("tool", "context")
            return ("object",)
        if particle_after == "に":
            return ("target", "context")
        if particle_after == "へ":
            return ("destination", "target", "context")
        if particle_after == "から":
            return ("source", "context")
        if particle_after == "として":
            return ("role_context", "context")
        if particle_after == "と":
            return ("target",)
        if particle_after == "で" and cls.has_following_predicate(next_tokens):
            return ("tool", "context")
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
    def heading_surface_candidates(cls, heading_path: list[str]) -> list[str]:
        candidates: list[str] = []

        def register(surface: str) -> None:
            normalized = cls.normalize_surface(surface)
            if not normalized:
                return
            if normalized not in {cls.normalize_surface(item) for item in candidates}:
                candidates.append(surface.strip())

        for heading in heading_path:
            trimmed = heading.strip()
            if not trimmed:
                continue
            register(trimmed)
            if "の" in trimmed:
                register(trimmed.split("の", 1)[0].strip())
            action_match = re.match(
                r"^(?P<prefix>.+?)\s+(?P<action>" + "|".join(cls.HEADING_ACTION_NOUNS) + r")$",
                trimmed,
            )
            if action_match is not None:
                register(action_match.group("prefix").strip())
        return candidates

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

    @classmethod
    def score_record(
        cls,
        *,
        suggested_type: str,
        surface: str,
        aliases: list[str],
        evidence_count: int,
        occurrence_count: int,
        heading_path_count: int,
        heading_hit_count: int,
        body_hit_count: int,
        roles: list[ConceptRole],
        feature_tags: list[str],
        first_fragment_index: int | None,
    ) -> float:
        score = 0.24
        score += min(0.08 * occurrence_count, 0.24)
        if heading_path_count:
            score += 0.08
        if heading_hit_count and body_hit_count:
            score += 0.08
        elif heading_hit_count and not body_hit_count:
            score -= 0.08
        if first_fragment_index == 0:
            score += 0.04
        if roles:
            score += 0.08
            if len(roles) == 1:
                score += 0.03
        if "tool" in roles or "context" in roles:
            score += 0.04
        if "feature:noun_chunk" in feature_tags:
            score += 0.06
        if (
            "chunk_type:code" in feature_tags
            or "feature:code_span" in feature_tags
            or "feature:file_token" in feature_tags
            or "feature:constant_token" in feature_tags
        ):
            score += 0.08
        if suggested_type in {"action", "event"} and any(alias != surface for alias in aliases):
            score += 0.06
        if surface in cls.SUSPICIOUS_GENERIC_SURFACES and suggested_type == "entity":
            score -= 0.12
        if evidence_count >= 2:
            score += 0.04
        if occurrence_count == 1 and len(surface) <= 3 and not re.search(r"[A-Za-z]", surface):
            score -= 0.08
        if any(
            tag in feature_tags
            for tag in (
                "feature:discourse_neighbor",
                "feature:discourse_marker",
                "feature:reference_pronoun",
            )
        ):
            score -= 0.08
        if any(
            tag in feature_tags
            for tag in ("feature:reference_neighbor", "feature:reference_marker")
        ):
            score -= 0.12
        if "feature:url_derived" in feature_tags:
            score -= 0.25
        if any(
            tag in feature_tags
            for tag in ("feature:sentence_end_neighbor", "feature:sentence_end_function")
        ):
            score -= 0.08
        return max(0.0, min(score, 0.88))

    @classmethod
    def review_priority(
        cls,
        *,
        surface: str,
        confidence: float,
        occurrence_count: int,
        heading_hit_count: int,
        body_hit_count: int,
        roles: list[ConceptRole],
        feature_tags: list[str],
        warning_count: int,
        warning_labels: list[str],
        parent_candidate_id: str | None = None,
    ) -> int:
        priority = int(confidence * 45)
        if roles:
            priority += 14
        if "source:shallow_role" in feature_tags:
            priority += 10
        if "feature:noun_chunk" in feature_tags:
            priority += 8
        if any(
            tag in feature_tags
            for tag in (
                "chunk_type:code",
                "feature:code_span",
                "feature:file_token",
                "feature:constant_token",
            )
        ):
            priority += 8
        if occurrence_count > 1:
            priority += 8
        if cls.STRONG_REVIEW_ROLES.intersection(roles):
            priority += 6
        if heading_hit_count and body_hit_count:
            priority += 12
        elif heading_hit_count:
            priority += 2
        if confidence < 0.35:
            priority -= 8
        if surface in cls.SUSPICIOUS_GENERIC_SURFACES:
            priority -= 10
        if occurrence_count == 1 and len(surface) <= 3 and not re.search(r"[A-Za-z]", surface):
            priority -= 8
        if any(
            tag in feature_tags
            for tag in (
                "feature:discourse_neighbor",
                "feature:discourse_marker",
                "feature:reference_pronoun",
                "feature:reference_neighbor",
                "feature:reference_marker",
                "feature:url_derived",
            )
        ):
            priority -= 16
        if warning_count:
            priority -= min(18, warning_count * 5)
        for label in warning_labels:
            priority -= cls.PRIORITY_DOWN_WARNING_LABELS.get(label, 0)
        return max(
            0,
            min(
                cls._apply_warning_priority_caps(
                    priority,
                    occurrence_count=occurrence_count,
                    warning_labels=warning_labels,
                    parent_candidate_id=parent_candidate_id,
                ),
                100,
            ),
        )

    @classmethod
    def _apply_warning_priority_caps(
        cls,
        priority: int,
        *,
        occurrence_count: int,
        warning_labels: list[str],
        parent_candidate_id: str | None,
    ) -> int:
        labels = set(warning_labels)
        has_weak_context = "weak_context_word" in labels
        has_generic_context = "generic_context_word" in labels
        has_subspan = "subspan_candidate" in labels
        has_granularity = "granularity_candidate" in labels

        if has_weak_context and (has_subspan or has_granularity):
            priority = min(priority, cls.WEAK_PARTIAL_PRIORITY_CAP)
        elif has_weak_context:
            if parent_candidate_id is None and occurrence_count <= 1:
                priority = min(priority, cls.WEAK_CONTEXT_STANDALONE_PRIORITY_CAP)
            else:
                priority = min(priority, cls.WEAK_CONTEXT_PRIORITY_CAP)

        if has_generic_context:
            priority = min(priority, cls.GENERIC_CONTEXT_PRIORITY_CAP)
        if "profile_context_term" in labels:
            priority = min(priority, cls.PROFILE_CONTEXT_PRIORITY_CAP)
        if "profile_suppressed_term" in labels:
            priority = min(priority, cls.PROFILE_SUPPRESSED_PRIORITY_CAP)
        if has_subspan:
            priority = min(priority, cls.SUBSPAN_PRIORITY_CAP)
        if has_granularity:
            priority = min(priority, cls.GRANULARITY_PRIORITY_CAP)
        return priority
