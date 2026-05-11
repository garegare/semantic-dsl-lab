import re
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha1
from typing import Any, Literal, cast

from semantic_dsl_lab.models.bootstrap import (
    CandidateWarning,
    ConceptCandidate,
    ConceptRole,
    ConceptSeedEntry,
)
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.engine_policy import CandidateExtractionPolicy
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.parse import ParsedToken, ParseResult
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository
from semantic_dsl_lab.services.concept_candidate_features import ConceptCandidateFeatures
from semantic_dsl_lab.services.normalization_service import NormalizationService


@dataclass
class ConceptCandidateRecord:
    surface: str
    normalization_cluster_id: str | None
    local_concept_id: str
    suggested_concept_id: str
    suggested_type: str
    aliases: list[str]
    source_fragment_ids: list[str]
    source_block_ids: list[str]
    evidence: list[str]
    roles: list[ConceptRole]
    heading_paths: list[list[str]]
    feature_tags: list[str]
    first_fragment_index: int | None
    heading_hit_count: int = 0
    body_hit_count: int = 0
    confidence_signal: float = 0.0


@dataclass(frozen=True)
class HeuristicConceptMatch:
    surface: str
    concept_type: str
    evidence_surface: str
    roles: tuple[ConceptRole, ...] = ()
    confidence: float = 0.0
    evidence_tags: tuple[str, ...] = ()


CandidateRelation = Literal["part_of", "subspan_of", "granularity_of"]


class ConceptCandidateExtractor:
    """実文から concept 候補を集約する。"""

    ENGLISH_STOPWORDS = {
        "a",
        "an",
        "and",
        "are",
        "as",
        "be",
        "by",
        "for",
        "from",
        "if",
        "in",
        "is",
        "must",
        "not",
        "of",
        "on",
        "or",
        "please",
        "should",
        "that",
        "the",
        "to",
        "when",
    }
    GENERIC_FUNCTION_SURFACES = {
        "latest",
        "ベスト",
        "あります",
        "こ",
        "別",
        "代わり",
        "ついて",
        "詳しく",
        "ため",
        "よう",
        "もの",
    }
    DISCOURSE_MARKER_SURFACES = {
        "同様",
        "さら",
        "さらに",
        "例えば",
        "ただし",
        "一方",
        "よって",
        "対して",
    }
    REFERENCE_PRONOUN_SURFACES = {"それら", "これら"}
    LOW_VALUE_CONTEXT_SURFACES = {"他"}
    JAPANESE_STOPWORDS = {
        "こと",
        "ため",
        "とき",
        "もの",
        "場合",
        "必要",
        "機能",
        "状態",
        "これら",
        "従って",
        "また",
        "など",
        "ください",
        "きます",
        "詳細",
        "参照",
        "参照する",
        "ご覧ください",
        "プラクティス",
        "必ず",
    }
    CONDITIONAL_CUES = {"場合", "とき", "時", "際"}
    ACTION_SUFFIXES = (
        "してください",
        "して下さい",
        "しないでください",
        "しない",
        "します",
        "する",
        "した",
        "して",
        "される",
        "された",
        "させる",
    )
    ACTION_PATTERN = re.compile(
        r"(?:^|[\s、。・,:;()\[\]{}]|[をがはにへでと])"
        r"(?P<surface>[A-Za-z][A-Za-z0-9_-]*|[一-龯ァ-ヶー][一-龯ぁ-んァ-ヶー]{1,20})"
        r"(?P<suffix>してください|して下さい|しないでください|しない|します|する|した|して|される|された|させる)"
    )
    ENTITY_CONTEXT_PATTERN = re.compile(
        r"(?:^|[\s、。・,:;()\[\]{}])"
        r"(?P<surface>"
        r"[A-Za-z][A-Za-z0-9_-]*(?:\s+[A-Za-z][A-Za-z0-9_-]*){0,2}"
        r"|"
        r"[一-龯ァ-ヶー][一-龯ァ-ヶーA-Za-z0-9_-]{1,30}"
        r")\s*(?=(?:を|が|は|に|へ|で|から|まで|と|や|の))"
    )
    REFERENCE_FRAGMENT_PATTERNS = (
        re.compile(r"詳しくは"),
        re.compile(r"詳細については"),
        re.compile(r"をご覧ください"),
        re.compile(r"を参照してください"),
    )
    URL_SLUG_SURFACE_RE = re.compile(r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+$")
    LONG_PHRASE_PARTICLES = ("を", "が", "は", "に", "へ", "で", "と", "から", "まで", "の")
    WEAK_CONTEXT_SURFACES = {
        "api",
        "github",
        "セキュリティ",
        "個人用",
        "組み込み",
        "追加",
        "付与",
        "同様",
        "同じよう",
    }
    GENERIC_CONTEXT_SURFACES = {
        "情報",
        "内容",
        "設定",
        "項目",
        "値",
        "対象",
    }
    GENERIC_CONTEXT_TOKENS = {
        "app",
        "apps",
        "file",
        "workflow",
        "ファイル",
        "ワークフロー",
    }
    PART_OF_PARENT_TOKENS = {"file", "ファイル"}
    STRONG_SIGNAL_FEATURE_TAGS = {
        "source:shallow_role",
        "chunk_type:code",
        "feature:code_span",
        "feature:file_token",
        "feature:constant_token",
    }
    STRONG_SIGNAL_ROLES = {"actor", "object", "target", "source", "destination", "event_source"}
    SHORT_HIRAGANA_FRAGMENT_RE = re.compile(r"^[ぁ-ゖー]{1,2}$")
    INFLECTION_TAIL_SURFACES = {"えば", "れば", "た", "て", "ます", "ません"}
    PREDICATE_TAIL_SURFACES = (
        "きません",
        "なります",
        "あって",
        "扱います",
        "制限されます",
        "できます",
        "されます",
        "しました",
        "します",
        "した",
        "して",
        "する",
        "された",
        "される",
        "ます",
        "ません",
    )
    PREDICATE_TAIL_PARTS = (
        "して",
        "した",
        "する",
        "され",
        "ます",
        "ません",
        "でき",
        "なり",
    )
    FUNCTION_WORD_PARTS = (
        "それら",
        "これら",
        "よって",
        "対して",
        "ただし",
        "例えば",
        "一方",
    )

    def __init__(
        self,
        concept_seed_entries: list[ConceptSeedEntry] | None = None,
        *,
        context_terms: list[str] | None = None,
        suppressed_terms: list[str] | None = None,
        manual_terms: list[str] | None = None,
        normalization_service: NormalizationService | None = None,
        candidate_extraction_policy: CandidateExtractionPolicy | None = None,
        engine_policy_repository: EnginePolicyRepository | None = None,
    ) -> None:
        self.concept_seed_entries = concept_seed_entries or []
        self.normalization_service = normalization_service or NormalizationService()
        repository = engine_policy_repository or EnginePolicyRepository()
        policy = candidate_extraction_policy or repository.load_candidate_extraction_policy()
        self.__class__ = self._build_configured_class(policy)
        self.context_terms = {
            self._candidate_key_for_surface(surface)
            for surface in (context_terms or [])
            if self._sanitize_surface(surface)
        }
        self.suppressed_terms = {
            self._candidate_key_for_surface(surface)
            for surface in (suppressed_terms or [])
            if self._sanitize_surface(surface)
        }
        self.manual_terms = {
            self._candidate_key_for_surface(surface)
            for surface in (manual_terms or [])
            if self._sanitize_surface(surface)
        }

    @classmethod
    def _build_configured_class(
        cls,
        policy: CandidateExtractionPolicy,
    ) -> type["ConceptCandidateExtractor"]:
        configured = cast(Any, type(f"{cls.__name__}Configured", (cls,), {}))
        configured.ENGLISH_STOPWORDS = set(policy.stopwords.english)
        configured.GENERIC_FUNCTION_SURFACES = set(policy.generic_function_surfaces)
        configured.DISCOURSE_MARKER_SURFACES = set(policy.discourse_marker_surfaces)
        configured.REFERENCE_PRONOUN_SURFACES = set(policy.reference_pronoun_surfaces)
        configured.LOW_VALUE_CONTEXT_SURFACES = set(policy.low_value_context_surfaces)
        configured.JAPANESE_STOPWORDS = set(policy.stopwords.japanese)
        configured.CONDITIONAL_CUES = set(policy.conditional_cues)
        configured.ACTION_SUFFIXES = tuple(policy.action_suffixes)
        configured.ACTION_PATTERN = re.compile(policy.action_pattern)
        configured.ENTITY_CONTEXT_PATTERN = re.compile(policy.entity_context_pattern)
        configured.REFERENCE_FRAGMENT_PATTERNS = tuple(
            re.compile(pattern) for pattern in policy.reference_fragment_patterns
        )
        configured.URL_SLUG_SURFACE_RE = re.compile(policy.url_slug_surface_pattern)
        configured.LONG_PHRASE_PARTICLES = tuple(policy.long_phrase_particles)
        configured.WEAK_CONTEXT_SURFACES = set(policy.weak_context_surfaces)
        configured.GENERIC_CONTEXT_SURFACES = set(policy.generic_context_surfaces)
        configured.GENERIC_CONTEXT_TOKENS = set(policy.generic_context_tokens)
        configured.PART_OF_PARENT_TOKENS = set(policy.part_of_parent_tokens)
        configured.STRONG_SIGNAL_FEATURE_TAGS = set(policy.strong_signal_feature_tags)
        configured.STRONG_SIGNAL_ROLES = set(policy.strong_signal_roles)
        configured.SHORT_HIRAGANA_FRAGMENT_RE = re.compile(
            policy.short_hiragana_fragment_pattern
        )
        configured.INFLECTION_TAIL_SURFACES = set(policy.inflection_tail_surfaces)
        configured.PREDICATE_TAIL_SURFACES = tuple(policy.predicate_tail_surfaces)
        configured.PREDICATE_TAIL_PARTS = tuple(policy.predicate_tail_parts)
        configured.FUNCTION_WORD_PARTS = tuple(policy.function_word_parts)
        return cast(type["ConceptCandidateExtractor"], configured)

    @staticmethod
    def _normalize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @staticmethod
    def _sanitize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip(" \t\r\n-:;,()[]{}"))

    @classmethod
    def _matches_variant(cls, text: str, variant: str) -> bool:
        if re.search(r"[A-Za-z]", variant):
            return re.search(rf"(?i)\b{re.escape(variant)}\b", text) is not None
        return variant in text

    @classmethod
    def _is_stopword(cls, surface: str) -> bool:
        normalized = cls._normalize_surface(surface)
        if not normalized:
            return True
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*(?:\s+[A-Za-z][A-Za-z0-9_-]*){0,2}", surface):
            return all(part.lower() in cls.ENGLISH_STOPWORDS for part in surface.split())
        return normalized in cls.JAPANESE_STOPWORDS

    @classmethod
    def _build_auto_concept_id(cls, surface: str) -> str:
        slug = re.sub(r"[^A-Za-z0-9]+", "_", surface.upper()).strip("_")
        if slug:
            return f"C_AUTO_{slug[:40]}"
        digest = sha1(surface.encode("utf-8")).hexdigest()[:10].upper()
        return f"C_AUTO_{digest}"

    @classmethod
    def _build_local_concept_id(cls, surface: str, suggested_type: str) -> str:
        normalized_surface = cls._normalize_surface(surface)
        slug = re.sub(r"[^A-Za-z0-9]+", "_", normalized_surface.upper()).strip("_")
        digest = sha1(f"{suggested_type}:{normalized_surface}".encode()).hexdigest()
        if slug:
            return f"DOC_CONCEPT:{slug[:24]}:{digest[:8].upper()}"
        return f"DOC_CONCEPT:{digest[:8].upper()}"

    @classmethod
    def _heuristic_type_priority(cls, concept_type: str) -> int:
        return {"event": 4, "action": 3, "result": 2, "entity": 1}.get(concept_type, 0)

    @staticmethod
    def _merge_match(
        existing: HeuristicConceptMatch | None,
        candidate: HeuristicConceptMatch,
    ) -> HeuristicConceptMatch:
        if existing is None:
            return candidate
        concept_type = existing.concept_type
        if candidate.confidence > existing.confidence:
            evidence_surface = candidate.evidence_surface
        else:
            evidence_surface = existing.evidence_surface
        if candidate.concept_type != existing.concept_type:
            concept_type = (
                candidate.concept_type
                if ConceptCandidateExtractor._heuristic_type_priority(candidate.concept_type)
                > ConceptCandidateExtractor._heuristic_type_priority(existing.concept_type)
                else existing.concept_type
            )
        return HeuristicConceptMatch(
            surface=(
                candidate.surface
                if candidate.confidence >= existing.confidence
                else existing.surface
            ),
            concept_type=concept_type,
            evidence_surface=evidence_surface,
            roles=tuple(dict.fromkeys([*existing.roles, *candidate.roles])),
            confidence=max(existing.confidence, candidate.confidence),
            evidence_tags=tuple(dict.fromkeys([*existing.evidence_tags, *candidate.evidence_tags])),
        )

    @classmethod
    def _extract_heuristic_matches(cls, fragment: AnalysisFragment) -> list[HeuristicConceptMatch]:
        matches: OrderedDict[str, HeuristicConceptMatch] = OrderedDict()

        for action_match in cls.ACTION_PATTERN.finditer(fragment.text):
            surface = cls._sanitize_surface(action_match.group("surface"))
            if cls._is_stopword(surface):
                continue
            suffix = action_match.group("suffix")
            concept_type = "event" if suffix in {"した", "された"} else "action"
            key = cls._normalize_surface(surface)
            matches[key] = HeuristicConceptMatch(
                surface=surface,
                concept_type=concept_type,
                evidence_surface=f"{surface}{suffix}",
                confidence=0.4,
            )

        for entity_match in cls.ENTITY_CONTEXT_PATTERN.finditer(fragment.text):
            surface = cls._sanitize_surface(entity_match.group("surface"))
            if cls._is_stopword(surface):
                continue
            key = cls._normalize_surface(surface)
            existing = matches.get(key)
            if (
                existing is not None
                and cls._heuristic_type_priority(existing.concept_type)
                >= cls._heuristic_type_priority("entity")
            ):
                continue
            matches[key] = HeuristicConceptMatch(
                surface=surface,
                concept_type="entity",
                evidence_surface=surface,
                confidence=0.3,
            )

        return list(matches.values())

    @staticmethod
    def _is_content_token(token: ParsedToken) -> bool:
        return (
            token.pos in {"noun", "proper_noun", "verb", "code"}
            and not token.is_stopword
            and "url_derived" not in token.features
        )

    @staticmethod
    def _gap_is_only_spacing(
        parse_result: ParseResult,
        left: ParsedToken,
        right: ParsedToken,
    ) -> bool:
        gap = parse_result.text[left.char_end : right.char_start]
        return bool(gap) and gap.strip() == ""

    @classmethod
    def _collect_compound_surface(
        cls,
        parse_result: ParseResult,
        start_index: int,
    ) -> tuple[str | None, int]:
        tokens = parse_result.tokens
        start_token = tokens[start_index]
        if start_token.pos not in {"noun", "proper_noun"} or start_token.is_stopword:
            return None, start_index

        last_index = start_index
        parts = [start_token.surface]
        for index in range(start_index + 1, len(tokens)):
            token = tokens[index]
            prev = tokens[last_index]
            if token.pos not in {"noun", "proper_noun"} or token.is_stopword:
                break
            if not cls._gap_is_only_spacing(parse_result, prev, token):
                break
            parts.append(token.surface)
            last_index = index

        if len(parts) == 1:
            return start_token.lemma or start_token.surface, start_index
        return " ".join(parts), last_index

    @classmethod
    def _particle_after(
        cls,
        tokens: list[ParsedToken],
        index: int,
    ) -> str | None:
        next_index = index + 1
        if next_index >= len(tokens):
            return None
        next_token = tokens[next_index]
        if next_token.pos == "particle":
            return next_token.surface
        return None

    @classmethod
    def _parsed_token_to_match(
        cls,
        token: ParsedToken,
        parse_result: ParseResult,
        token_index: int,
        next_tokens: list[ParsedToken],
    ) -> HeuristicConceptMatch | None:
        if not cls._is_content_token(token):
            return None
        surface = token.lemma or token.surface
        concept_type = "entity"
        particle_after = cls._particle_after(parse_result.tokens, token_index)

        if token.pos == "verb":
            concept_type = "event" if "conditional" in token.features else "action"
        elif "sahen" in token.features:
            has_verb_tail = any(
                next_token.pos in {"verb", "auxiliary"} for next_token in next_tokens
            )
            has_conditional_cue = any(
                next_token.surface in cls.CONDITIONAL_CUES for next_token in next_tokens
            )
            if has_verb_tail:
                concept_type = "event" if has_conditional_cue else "action"
        elif particle_after in {"を", "が", "は", "に", "へ", "と"}:
            concept_type = "entity"
        if (
            concept_type in {"action", "event"}
            and token.pos == "noun"
            and "sahen" in token.features
        ):
            surface = token.lemma if token.lemma.endswith("する") else f"{token.lemma}する"
        if concept_type == "entity":
            surface = token.lemma or token.surface
        normalized_surface = cls._sanitize_surface(surface)
        if cls._is_stopword(normalized_surface):
            return None
        return HeuristicConceptMatch(
            surface=normalized_surface,
            concept_type=concept_type,
            evidence_surface=parse_result.text[token.char_start : token.char_end],
            roles=ConceptCandidateFeatures.infer_roles(token, particle_after, next_tokens),
            confidence=0.32 + (0.1 if concept_type in {"action", "event"} else 0.0),
            evidence_tags=(
                "source:token",
                *tuple(f"feature:{feature}" for feature in token.features),
            ),
        )

    @staticmethod
    def _concept_roles_from_shallow_role(
        role: str,
        evidence: list[str],
    ) -> tuple[ConceptRole, ...]:
        if role == "object":
            return ("object",)
        if role == "tool":
            return ("tool", "context")
        if role == "source":
            return ("source", "context")
        if role == "destination":
            return ("destination", "target", "context")
        if role == "role_context":
            return ("role_context", "context")
        if role == "context":
            if any(item.startswith("pattern:XにYする") for item in evidence):
                return ("target", "context")
            return ("context",)
        if role == "subject":
            if any("conditional_subject" == item for item in evidence):
                return ("event_source", "actor")
            if any("pattern:Xは対象外" == item for item in evidence):
                return ("target", "topic")
            return ("actor",)
        if role == "result":
            return ("result", "context")
        return ()

    @staticmethod
    def _concept_type_from_shallow_role(role: str) -> str:
        if role == "action":
            return "action"
        if role == "event":
            return "event"
        if role == "result":
            return "result"
        return "entity"

    @classmethod
    def _heading_matches(cls, fragment: AnalysisFragment) -> list[HeuristicConceptMatch]:
        matches: list[HeuristicConceptMatch] = []
        for heading_surface in ConceptCandidateFeatures.heading_surface_candidates(
            fragment.heading_path
        ):
            normalized_surface = cls._sanitize_surface(heading_surface)
            if not normalized_surface or cls._is_stopword(normalized_surface):
                continue
            evidence_tags = ["source:heading", "feature:heading_context"]
            if cls._normalize_surface(normalized_surface) not in cls._normalize_surface(
                fragment.text
            ):
                evidence_tags.append("feature:heading_only")
            matches.append(
                HeuristicConceptMatch(
                    surface=normalized_surface,
                    concept_type="entity",
                    evidence_surface=normalized_surface,
                    confidence=0.22,
                    evidence_tags=tuple(evidence_tags),
                )
            )
        return matches

    @classmethod
    def _candidate_key_for_surface(cls, surface: str) -> str:
        return cls._normalize_surface(cls._sanitize_surface(surface))

    @classmethod
    def _feature_tags_from_evidence(cls, evidence: list[str]) -> list[str]:
        tags: list[str] = []
        for item in evidence:
            tags.extend(re.findall(r"(?:feature|source|chunk_type|role):[^:]+", item))
        return tags

    @classmethod
    def _fragment_is_reference_like(cls, text: str) -> bool:
        return any(pattern.search(text) is not None for pattern in cls.REFERENCE_FRAGMENT_PATTERNS)

    @classmethod
    def _candidate_is_generic_function_word(cls, candidate: ConceptCandidate) -> bool:
        return cls._candidate_key_for_surface(candidate.surface) in {
            cls._candidate_key_for_surface(surface) for surface in cls.GENERIC_FUNCTION_SURFACES
        }

    @classmethod
    def _surface_is_short_hiragana_fragment(cls, surface: str) -> bool:
        normalized = cls._sanitize_surface(surface)
        return cls.SHORT_HIRAGANA_FRAGMENT_RE.fullmatch(normalized) is not None

    @classmethod
    def _surface_is_inflection_tail_fragment(cls, surface: str) -> bool:
        normalized = cls._candidate_key_for_surface(surface)
        inflection_tails = {
            cls._candidate_key_for_surface(item) for item in cls.INFLECTION_TAIL_SURFACES
        }
        return normalized in inflection_tails

    @classmethod
    def _surface_is_discourse_marker(cls, surface: str) -> bool:
        normalized = cls._candidate_key_for_surface(surface)
        return normalized in {
            cls._candidate_key_for_surface(item)
            for item in {*cls.DISCOURSE_MARKER_SURFACES, *cls.REFERENCE_PRONOUN_SURFACES}
        }

    @classmethod
    def _surface_is_function_word_candidate(cls, surface: str) -> bool:
        normalized = cls._candidate_key_for_surface(surface)
        low_value_contexts = {
            cls._candidate_key_for_surface(item) for item in cls.LOW_VALUE_CONTEXT_SURFACES
        }
        if normalized in low_value_contexts:
            return True
        return cls._surface_is_short_hiragana_fragment(
            surface
        ) or cls._surface_is_inflection_tail_fragment(surface)

    @classmethod
    def _surface_has_predicate_tail(cls, surface: str) -> bool:
        normalized = cls._sanitize_surface(surface)
        if not normalized:
            return False
        return normalized.endswith(cls.PREDICATE_TAIL_SURFACES)

    @classmethod
    def _surface_looks_like_broken_chunk(cls, surface: str) -> bool:
        normalized = cls._sanitize_surface(surface)
        if not normalized:
            return False
        has_function_word_part = any(part in normalized for part in cls.FUNCTION_WORD_PARTS)
        has_predicate_tail = cls._surface_has_predicate_tail(normalized)
        has_predicate_part = any(part in normalized for part in cls.PREDICATE_TAIL_PARTS)
        return (
            has_predicate_tail
            and has_function_word_part
            or normalized.startswith(("アクセスして", "対して", "よって"))
            or (
                has_predicate_part
                and any(part in normalized for part in cls.REFERENCE_PRONOUN_SURFACES)
            )
        )

    @classmethod
    def _candidate_is_url_slug(cls, candidate: ConceptCandidate) -> bool:
        normalized = cls._sanitize_surface(candidate.surface)
        return cls.URL_SLUG_SURFACE_RE.fullmatch(normalized) is not None

    @classmethod
    def _candidate_is_heading_only(cls, candidate: ConceptCandidate) -> bool:
        feature_tags = set(cls._feature_tags_from_evidence(candidate.evidence))
        return (
            any(":heading:" in evidence for evidence in candidate.evidence)
            and "source:chunk" not in feature_tags
            and "source:shallow_role" not in feature_tags
            and "source:token" not in feature_tags
            and all(
                ":heading:" in evidence or ":heading_context:" in evidence
                for evidence in candidate.evidence
            )
        )

    @classmethod
    def _candidate_is_heading_sentence_like(cls, candidate: ConceptCandidate) -> bool:
        if not candidate.surface:
            return False
        return cls._candidate_is_heading_only(candidate) and cls._surface_looks_like_sentence(
            candidate.surface
        )

    @classmethod
    def _candidate_is_long_phrase(cls, candidate: ConceptCandidate) -> bool:
        return len(candidate.surface) >= 14 or len(candidate.surface.split()) >= 4

    @classmethod
    def _candidate_is_section_title_candidate(cls, candidate: ConceptCandidate) -> bool:
        return cls._candidate_is_heading_only(candidate) and cls._candidate_is_long_phrase(
            candidate
        )

    @classmethod
    def _candidate_is_long_heading_candidate(cls, candidate: ConceptCandidate) -> bool:
        return cls._candidate_is_heading_only(candidate) and (
            cls._candidate_is_long_phrase(candidate)
            or cls._surface_looks_like_sentence(candidate.surface)
        )

    @classmethod
    def _surface_looks_like_sentence(cls, surface: str) -> bool:
        return (
            any(particle in surface for particle in cls.LONG_PHRASE_PARTICLES)
            or surface.endswith("する")
            or surface.endswith("できる")
            or surface.endswith("できます")
        )

    @classmethod
    def _candidate_is_reference_derived(
        cls,
        candidate: ConceptCandidate,
        fragment_by_id: dict[str, AnalysisFragment],
    ) -> bool:
        feature_tags = set(cls._feature_tags_from_evidence(candidate.evidence))
        if "feature:url_derived" in feature_tags:
            return True
        if cls._candidate_is_url_slug(candidate):
            return True
        if "feature:reference_marker" in feature_tags:
            return True
        if not candidate.source_fragment_ids:
            return False
        source_texts = [
            fragment_by_id[fragment_id].text
            for fragment_id in candidate.source_fragment_ids
            if fragment_id in fragment_by_id
        ]
        if not source_texts:
            return False
        return all(cls._fragment_is_reference_like(text) for text in source_texts)

    @classmethod
    def _should_exclude_candidate(
        cls,
        candidate: ConceptCandidate,
        fragment_by_id: dict[str, AnalysisFragment],
    ) -> bool:
        feature_tags = set(cls._feature_tags_from_evidence(candidate.evidence))
        if cls._candidate_is_url_slug(candidate):
            return True
        if cls._candidate_is_generic_function_word(candidate):
            return True
        if cls._surface_is_short_hiragana_fragment(candidate.surface):
            return True
        if cls._surface_is_inflection_tail_fragment(candidate.surface):
            return True
        if cls._surface_is_discourse_marker(candidate.surface) and not candidate.roles:
            return True
        if cls._surface_is_function_word_candidate(candidate.surface) and not candidate.roles:
            return True
        if cls._surface_looks_like_broken_chunk(candidate.surface):
            return True
        if (
            candidate.suggested_type == "entity"
            and not candidate.roles
            and cls._surface_has_predicate_tail(candidate.surface)
            and not cls._candidate_is_heading_sentence_like(candidate)
        ):
            return True
        if (
            cls._candidate_is_reference_derived(candidate, fragment_by_id)
            and not candidate.roles
            and not {
                "chunk_type:code",
                "feature:code_span",
                "feature:file_token",
                "feature:constant_token",
            }
            & feature_tags
        ):
            return True
        return False

    @classmethod
    def _surface_is_subspan_of(cls, child_surface: str, parent_surface: str) -> bool:
        child = cls._candidate_key_for_surface(child_surface)
        parent = cls._candidate_key_for_surface(parent_surface)
        if not child or child == parent or len(child) >= len(parent):
            return False
        child_parts = child.split()
        parent_parts = parent.split()
        if len(parent_parts) > len(child_parts) >= 1:
            for index in range(len(parent_parts) - len(child_parts) + 1):
                if parent_parts[index : index + len(child_parts)] == child_parts:
                    return True
        return child in parent

    @classmethod
    def _surface_tokens(cls, surface: str) -> list[str]:
        normalized = cls._candidate_key_for_surface(surface)
        if not normalized:
            return []
        return re.findall(r"\.[a-z0-9_]+|[a-z0-9_]+|[ァ-ヶー]+|[一-龠々]+|[ぁ-ゖ]+", normalized)

    @classmethod
    def _surface_is_granularity_pair(cls, child_surface: str, parent_surface: str) -> bool:
        child_tokens = cls._surface_tokens(child_surface)
        parent_tokens = cls._surface_tokens(parent_surface)
        child_normalized = cls._candidate_key_for_surface(child_surface)
        parent_normalized = cls._candidate_key_for_surface(parent_surface)
        if not child_tokens or not parent_tokens or not child_normalized or not parent_normalized:
            return False
        if child_normalized in cls.GENERIC_CONTEXT_TOKENS:
            return False
        if (
            len(child_tokens) == 1
            and parent_normalized.endswith(child_normalized)
            and len(parent_normalized) > len(child_normalized)
        ):
            return True
        if len(child_tokens) != 1 or len(parent_tokens) <= len(child_tokens):
            return False
        return parent_normalized.endswith(child_normalized)

    @classmethod
    def _surface_is_part_of_pair(cls, child_surface: str, parent_surface: str) -> bool:
        child_tokens = cls._surface_tokens(child_surface)
        parent_tokens = cls._surface_tokens(parent_surface)
        if not child_tokens or not parent_tokens:
            return False
        if len(child_tokens) != 1 or len(parent_tokens) <= len(child_tokens):
            return False
        return cls._surface_is_subspan_of(child_surface, parent_surface) and (
            parent_tokens[-1] in cls.PART_OF_PARENT_TOKENS
            or child_tokens[0].startswith(".")
        )

    @classmethod
    def _relation_to_parent(
        cls,
        child: ConceptCandidate,
        parent: ConceptCandidate,
    ) -> CandidateRelation | None:
        if cls._surface_is_granularity_pair(child.surface, parent.surface):
            return "granularity_of"
        if cls._surface_is_part_of_pair(child.surface, parent.surface):
            return "part_of"
        if cls._surface_is_subspan_of(child.surface, parent.surface):
            return "subspan_of"
        return None

    @classmethod
    def _candidates_share_local_context(
        cls,
        left: ConceptCandidate,
        right: ConceptCandidate,
    ) -> bool:
        return bool(
            set(left.source_fragment_ids) & set(right.source_fragment_ids)
            or set(left.source_block_ids) & set(right.source_block_ids)
            or {" > ".join(path) for path in left.heading_paths if path}.intersection(
                {" > ".join(path) for path in right.heading_paths if path}
            )
        )

    @classmethod
    def _candidate_can_be_relation_parent(cls, candidate: ConceptCandidate) -> bool:
        return not (
            cls._candidate_is_heading_sentence_like(candidate)
            or cls._candidate_is_long_heading_candidate(candidate)
        )

    @classmethod
    def _assign_candidate_relations(cls, candidates: list[ConceptCandidate]) -> None:
        for candidate in candidates:
            best_parent: ConceptCandidate | None = None
            best_relation: CandidateRelation | None = None
            for other in candidates:
                if candidate.candidate_id == other.candidate_id:
                    continue
                if not cls._candidates_share_local_context(candidate, other):
                    continue
                if not cls._candidate_can_be_relation_parent(other):
                    continue
                relation = cls._relation_to_parent(candidate, other)
                if relation is None:
                    continue
                if best_parent is None or (
                    len(other.surface),
                    other.occurrence_count,
                    other.confidence,
                ) > (
                    len(best_parent.surface),
                    best_parent.occurrence_count,
                    best_parent.confidence,
                ):
                    best_parent = other
                    best_relation = relation
            if best_parent is None:
                continue
            candidate.parent_candidate_id = best_parent.candidate_id
            candidate.suppressed_by_candidate_id = best_parent.candidate_id
            candidate.candidate_relation = best_relation

    @classmethod
    def _candidate_has_strong_signal(cls, candidate: ConceptCandidate) -> bool:
        feature_tags = set(cls._feature_tags_from_evidence(candidate.evidence))
        return bool(
            cls.STRONG_SIGNAL_ROLES.intersection(candidate.roles)
            or cls.STRONG_SIGNAL_FEATURE_TAGS.intersection(feature_tags)
        )

    @classmethod
    def _candidate_is_weak_context_word(cls, candidate: ConceptCandidate) -> bool:
        return cls._candidate_key_for_surface(candidate.surface) in {
            cls._candidate_key_for_surface(surface) for surface in cls.WEAK_CONTEXT_SURFACES
        }

    @classmethod
    def _candidate_is_generic_context_word(cls, candidate: ConceptCandidate) -> bool:
        return cls._candidate_key_for_surface(candidate.surface) in {
            cls._candidate_key_for_surface(surface) for surface in cls.GENERIC_CONTEXT_SURFACES
        }

    @classmethod
    def _candidate_is_weak_standalone(cls, candidate: ConceptCandidate) -> bool:
        if not cls._candidate_is_weak_context_word(candidate):
            return False
        if cls._candidate_has_strong_signal(candidate):
            return False
        return candidate.parent_candidate_id is None

    def _build_candidate_warnings(
        self,
        candidates: list[ConceptCandidate],
        analysis_fragments: list[AnalysisFragment],
        parsed_fragments: dict[str, ParseResult] | None,
    ) -> dict[str, list[CandidateWarning]]:
        cls = type(self)
        warnings_by_candidate_id: dict[str, list[CandidateWarning]] = {}
        candidate_by_surface = {
            cls._candidate_key_for_surface(candidate.surface): candidate for candidate in candidates
        }
        fragment_by_id = {fragment.fragment_id: fragment for fragment in analysis_fragments}
        warning_index = 1

        def register(
            candidate: ConceptCandidate | None,
            fragment_id: str,
            warning_label: str,
            message: str,
            evidence: list[str],
            *,
            severity: Literal["info", "warning", "needs_review"] = "warning",
        ) -> None:
            nonlocal warning_index
            if candidate is None:
                return
            warning = CandidateWarning(
                warning_id=f"CW-{warning_index:03d}",
                candidate_id=candidate.candidate_id,
                fragment_id=fragment_id,
                warning_label=warning_label,
                message=message,
                evidence=evidence,
                severity=severity,
            )
            warning_index += 1
            warnings_by_candidate_id.setdefault(candidate.candidate_id, []).append(warning)

        suspicious_combo_rules = (
            (
                {"secret", "credential", "認証資格情報", "資格情報", "シークレット"},
                {"取り消す"},
                "unnatural_object_action_combo",
                "secret 系の object に 取り消す を直接結び付けているため review が必要です。",
            ),
            (
                {"system", "システム"},
                {"共有する"},
                "unnatural_object_action_combo",
                "system 系の object に 共有する を結び付けており不自然な可能性があります。",
            ),
        )

        for candidate in candidates:
            normalized_surface = cls._candidate_key_for_surface(candidate.surface)
            fragment_id = candidate.source_fragment_ids[0] if candidate.source_fragment_ids else ""
            if cls._candidate_is_generic_function_word(candidate):
                register(
                    candidate,
                    fragment_id,
                    "generic_function_word",
                    (
                        f"{candidate.surface} は文機能語・一般語寄りのため "
                        "concept 候補の優先度を下げます。"
                    ),
                    [*candidate.evidence, "warning:generic_function_word"],
                    severity="info",
                )
            if cls._surface_is_function_word_candidate(candidate.surface):
                register(
                    candidate,
                    fragment_id,
                    "function_word_candidate",
                    (
                        f"{candidate.surface} は助詞/助動詞・短い一般語・活用断片寄りのため "
                        "review 優先度を下げます。"
                    ),
                    [*candidate.evidence, "warning:function_word_candidate"],
                    severity="info",
                )
            if cls._surface_is_inflection_tail_fragment(candidate.surface):
                register(
                    candidate,
                    fragment_id,
                    "inflection_tail_candidate",
                    f"{candidate.surface} は活用語尾だけの断片候補です。",
                    [*candidate.evidence, "warning:inflection_tail_candidate"],
                    severity="info",
                )
            if cls._surface_is_discourse_marker(candidate.surface):
                register(
                    candidate,
                    fragment_id,
                    "discourse_marker_candidate",
                    f"{candidate.surface} は文脈語・接続語寄りの候補です。",
                    [*candidate.evidence, "warning:discourse_marker_candidate"],
                    severity="info",
                )
            if cls._surface_looks_like_broken_chunk(candidate.surface):
                register(
                    candidate,
                    fragment_id,
                    "broken_chunk_candidate",
                    (
                        f"{candidate.surface} は noun_chunk として壊れた断片の可能性が高く、"
                        "entity 候補の優先度を下げます。"
                    ),
                    [*candidate.evidence, "warning:broken_chunk_candidate"],
                    severity="info",
                )
            if cls._candidate_is_reference_derived(candidate, fragment_by_id):
                register(
                    candidate,
                    fragment_id,
                    "reference_derived_candidate",
                    f"{candidate.surface} は参照文または URL 由来の候補として検出されました。",
                    [*candidate.evidence, "warning:reference_derived_candidate"],
                    severity="info",
                )
            if cls._candidate_is_heading_sentence_like(candidate):
                register(
                    candidate,
                    fragment_id,
                    "heading_sentence_candidate",
                    (
                        f"{candidate.surface} は見出し/文型寄りのため concept より "
                        "template/profile/heading 側の確認が適しています。"
                    ),
                    [*candidate.evidence, "warning:heading_sentence_candidate"],
                    severity="info",
                )
            if cls._candidate_is_section_title_candidate(candidate):
                register(
                    candidate,
                    fragment_id,
                    "section_title_candidate",
                    (
                        f"{candidate.surface} は heading 由来の節タイトル候補で、"
                        " concept より文書構造・template 側の確認が適しています。"
                    ),
                    [*candidate.evidence, "warning:section_title_candidate"],
                    severity="info",
                )
            if cls._candidate_is_long_heading_candidate(candidate):
                register(
                    candidate,
                    fragment_id,
                    "long_heading_candidate",
                    (
                        f"{candidate.surface} は長い見出し候補のため concept 確認の"
                        " 上位から外します。"
                    ),
                    [*candidate.evidence, "warning:long_heading_candidate"],
                    severity="info",
                )
            if cls._candidate_is_long_phrase(candidate) and cls._surface_looks_like_sentence(
                candidate.surface
            ):
                register(
                    candidate,
                    fragment_id,
                    "long_phrase_candidate",
                    f"{candidate.surface} は長い句のため concept 候補の優先度を下げます。",
                    [*candidate.evidence, "warning:long_phrase_candidate"],
                    severity="info",
                )
            if cls._candidate_is_weak_context_word(candidate):
                register(
                    candidate,
                    fragment_id,
                    "weak_context_word",
                    (
                        f"{candidate.surface} は複合候補の構成要素としては有効ですが、"
                        " 単独 concept としては弱い文脈語です。"
                    ),
                    [*candidate.evidence, "warning:weak_context_word"],
                    severity="info",
                )
            if cls._candidate_is_generic_context_word(candidate):
                register(
                    candidate,
                    fragment_id,
                    "generic_context_word",
                    (
                        f"{candidate.surface} は単独では汎用的すぎるため、"
                        " context/suppressed 候補として扱うのが安全です。"
                    ),
                    [*candidate.evidence, "warning:generic_context_word"],
                    severity="info",
                )
            if cls._candidate_is_weak_standalone(candidate):
                register(
                    candidate,
                    fragment_id,
                    "weak_standalone_candidate",
                    (
                        f"{candidate.surface} は単独候補としての意味が弱いため"
                        " review 優先度を下げます。"
                    ),
                    [*candidate.evidence, "warning:weak_standalone_candidate"],
                    severity="info",
                )
            if candidate.parent_candidate_id is not None:
                relation_label = (
                    "granularity_candidate"
                    if candidate.candidate_relation == "granularity_of"
                    else "subspan_candidate"
                )
                register(
                    candidate,
                    fragment_id,
                    relation_label,
                    (
                        f"{candidate.surface} はより長い親候補との relation="
                        f"{candidate.candidate_relation} を持つ部分候補です。"
                    ),
                    [
                        *candidate.evidence,
                        f"parent_candidate_id:{candidate.parent_candidate_id}",
                        f"candidate_relation:{candidate.candidate_relation}",
                        f"warning:{relation_label}",
                    ],
                    severity="info",
                )
            if candidate.surface in {"使用", "利用", "詳細"} and (
                set(candidate.roles) & {"object", "context", "result"}
                or candidate.suggested_type in {"entity", "action"}
            ):
                register(
                    candidate,
                    fragment_id,
                    "generic_surface_role",
                    f"{candidate.surface} は generic な語で、role 解釈の見直しが必要です。",
                    [*candidate.evidence, "warning:generic_surface_role"],
                    severity="needs_review",
                )
            if normalized_surface in self.context_terms:
                register(
                    candidate,
                    fragment_id,
                    "profile_context_term",
                    (
                        f"{candidate.surface} は profile の context_terms に含まれるため、"
                        " concept 候補としては控えめに扱います。"
                    ),
                    [*candidate.evidence, "warning:profile_context_term"],
                    severity="info",
                )
            if normalized_surface in self.suppressed_terms:
                register(
                    candidate,
                    fragment_id,
                    "profile_suppressed_term",
                    (
                        f"{candidate.surface} は profile の suppressed_terms に含まれるため、"
                        " suppressed 側の確認が適しています。"
                    ),
                    [*candidate.evidence, "warning:profile_suppressed_term"],
                    severity="info",
                )
            if normalized_surface in self.manual_terms:
                register(
                    candidate,
                    fragment_id,
                    "profile_manual_term",
                    (
                        f"{candidate.surface} は profile の manual_terms に含まれるため、"
                        " 人間確認前提で扱います。"
                    ),
                    [*candidate.evidence, "warning:profile_manual_term"],
                    severity="needs_review",
                )
            if "feature:url_derived" in set(
                cls._feature_tags_from_evidence(candidate.evidence)
            ) and set(candidate.roles) & {
                "object",
                "tool",
                "target",
                "source",
                "destination",
            }:
                register(
                    candidate,
                    fragment_id,
                    "url_role_candidate",
                    "URL 由来の候補だけで role が成立しているため review が必要です。",
                    [*candidate.evidence, "warning:url_role_candidate"],
                    severity="needs_review",
                )
            candidate_by_surface[normalized_surface] = candidate

        if not parsed_fragments:
            return warnings_by_candidate_id

        for fragment_id, parse_result in parsed_fragments.items():
            fragment = fragment_by_id.get(fragment_id)
            if fragment is None:
                continue
            action_roles = [
                role for role in parse_result.shallow_roles if role.role in {"action", "event"}
            ]
            object_roles = [
                role
                for role in parse_result.shallow_roles
                if role.role in {"object", "context", "source", "destination", "role_context"}
            ]
            for object_role in object_roles:
                object_candidate = candidate_by_surface.get(
                    cls._candidate_key_for_surface(object_role.lemma or object_role.surface)
                )
                for action_role in action_roles:
                    normalized_object = cls._candidate_key_for_surface(
                        object_role.lemma or object_role.surface
                    )
                    normalized_action = cls._candidate_key_for_surface(action_role.lemma)
                    for object_surfaces, action_surfaces, label, message in suspicious_combo_rules:
                        normalized_object_surfaces = {
                            cls._candidate_key_for_surface(item) for item in object_surfaces
                        }
                        normalized_action_surfaces = {
                            cls._candidate_key_for_surface(item) for item in action_surfaces
                        }
                        if (
                            normalized_object in normalized_object_surfaces
                            and normalized_action in normalized_action_surfaces
                        ):
                            action_candidate = candidate_by_surface.get(normalized_action)
                            evidence = [
                                f"{fragment_id}:{fragment.text}",
                                f"pattern:{object_role.surface}->{action_role.lemma}",
                                f"shallow_role:{object_role.role}",
                            ]
                            register(
                                object_candidate,
                                fragment_id,
                                label,
                                message,
                                evidence,
                                severity="needs_review",
                            )
                            register(
                                action_candidate,
                                fragment_id,
                                label,
                                message,
                                evidence,
                                severity="needs_review",
                            )

        return warnings_by_candidate_id

    @staticmethod
    def _token_index_by_id(parse_result: ParseResult) -> dict[str, int]:
        return {token.token_id: index for index, token in enumerate(parse_result.tokens)}

    @classmethod
    def _chunk_is_nominalized_predicate(
        cls,
        parse_result: ParseResult,
        chunk_token_indices: list[int],
    ) -> bool:
        if len(chunk_token_indices) != 1:
            return False
        token = parse_result.tokens[chunk_token_indices[0]]
        if token.pos not in {"noun", "proper_noun"}:
            return False
        if "sahen" not in token.features:
            return False
        next_token_index = chunk_token_indices[0] + 1
        if next_token_index >= len(parse_result.tokens):
            return False
        next_token = parse_result.tokens[next_token_index]
        return next_token.pos in {"verb", "auxiliary"}

    @classmethod
    def _extract_parsed_matches(
        cls,
        parse_result: ParseResult,
    ) -> list[HeuristicConceptMatch]:
        matches: OrderedDict[str, HeuristicConceptMatch] = OrderedDict()
        covered_indices: set[int] = set()
        token_index_by_id = cls._token_index_by_id(parse_result)

        for chunk in parse_result.chunks:
            if chunk.chunk_type not in {"noun_chunk", "code"}:
                continue
            chunk_token_indices = [
                token_index_by_id[token_id]
                for token_id in chunk.token_ids
                if token_id in token_index_by_id
            ]
            if cls._chunk_is_nominalized_predicate(parse_result, chunk_token_indices):
                continue
            normalized_surface = cls._sanitize_surface(
                cls._normalize_surface(chunk.surface)
                and chunk.surface
            )
            if not normalized_surface or cls._is_stopword(normalized_surface):
                continue
            key = cls._normalize_surface(normalized_surface)
            matches[key] = cls._merge_match(
                matches.get(key),
                HeuristicConceptMatch(
                    surface=normalized_surface,
                    concept_type="entity",
                    evidence_surface=chunk.surface,
                    confidence=max(0.35, chunk.score),
                    evidence_tags=(
                        "source:chunk",
                        f"chunk_type:{chunk.chunk_type}",
                        "feature:noun_chunk",
                        *tuple(f"feature:{feature}" for feature in chunk.features),
                    ),
                ),
            )

        for shallow_role in parse_result.shallow_roles:
            surface = cls._sanitize_surface(
                shallow_role.lemma
                if shallow_role.role in {"action", "event"}
                else shallow_role.surface
            )
            if not surface or cls._is_stopword(surface):
                continue
            key = cls._normalize_surface(surface)
            matches[key] = cls._merge_match(
                matches.get(key),
                HeuristicConceptMatch(
                    surface=surface,
                    concept_type=cls._concept_type_from_shallow_role(shallow_role.role),
                    evidence_surface=shallow_role.surface,
                    roles=cls._concept_roles_from_shallow_role(
                        shallow_role.role,
                        shallow_role.evidence,
                    ),
                    confidence=max(0.4, shallow_role.confidence),
                    evidence_tags=tuple(
                        dict.fromkeys(
                            [
                                "source:shallow_role",
                                f"role:{shallow_role.role}",
                                *shallow_role.evidence,
                            ]
                        )
                    ),
                ),
            )

        for index, token in enumerate(parse_result.tokens):
            compound_surface, compound_last_index = cls._collect_compound_surface(
                parse_result, index
            )
            if compound_surface is not None and compound_last_index > index:
                normalized_compound = cls._sanitize_surface(compound_surface)
                if not cls._is_stopword(normalized_compound):
                    evidence_surface = parse_result.text[
                        token.char_start : parse_result.tokens[compound_last_index].char_end
                    ]
                    key = cls._normalize_surface(normalized_compound)
                    matches[key] = cls._merge_match(
                        matches.get(key),
                        HeuristicConceptMatch(
                            surface=normalized_compound,
                            concept_type="entity",
                            evidence_surface=evidence_surface,
                            confidence=0.45,
                            evidence_tags=(
                                "source:compound_token",
                                "feature:noun_chunk",
                            ),
                        ),
                    )
                    covered_indices.update(range(index, compound_last_index + 1))

        for index, token in enumerate(parse_result.tokens):
            if index in covered_indices and token.pos in {"noun", "proper_noun"}:
                continue
            next_tokens = parse_result.tokens[index + 1 : index + 5]
            match = cls._parsed_token_to_match(token, parse_result, index, next_tokens)
            if match is None:
                continue
            key = cls._normalize_surface(match.surface)
            matches[key] = cls._merge_match(matches.get(key), match)
        return list(matches.values())

    def extract(
        self,
        analysis_fragments: list[AnalysisFragment],
        existing_concepts: list[Concept],
        parsed_fragments: dict[str, ParseResult] | None = None,
    ) -> list[ConceptCandidate]:
        """辞書未収載の surface を候補化する。"""
        known_concept_ids = {concept.concept_id for concept in existing_concepts}
        known_surfaces = {
            self._normalize_surface(expanded_surface)
            for concept in existing_concepts
            for expanded_surface in self.normalization_service.expand_aliases(
                [concept.canonical_name, *concept.aliases],
                "concept",
            )
        }
        fragment_by_id = {fragment.fragment_id: fragment for fragment in analysis_fragments}
        aggregated: OrderedDict[str, ConceptCandidateRecord] = OrderedDict()

        for fragment_index, fragment in enumerate(analysis_fragments):
            for spec in self.concept_seed_entries:
                canonical = self.normalization_service.normalize_surface(spec.canonical, "concept")
                normalization_cluster_id = self.normalization_service.cluster_id_for_surface(
                    canonical,
                    "concept",
                )
                aggregate_key = normalization_cluster_id or self._normalize_surface(canonical)
                if spec.concept_id in known_concept_ids:
                    continue
                if self._normalize_surface(canonical) in known_surfaces:
                    continue
                matched_variants = [
                    variant
                    for variant in spec.variants
                    if self._matches_variant(fragment.text, variant)
                ]
                if not matched_variants:
                    continue
                record = aggregated.setdefault(
                    aggregate_key,
                    ConceptCandidateRecord(
                        surface=canonical,
                        normalization_cluster_id=normalization_cluster_id,
                        local_concept_id=self._build_local_concept_id(
                            canonical,
                            spec.concept_type,
                        ),
                        suggested_concept_id=spec.concept_id,
                        suggested_type=spec.concept_type,
                        aliases=[],
                        source_fragment_ids=[],
                        source_block_ids=[],
                        evidence=[],
                        roles=[],
                        heading_paths=[],
                        feature_tags=[],
                        first_fragment_index=fragment_index,
                        heading_hit_count=0,
                        body_hit_count=0,
                        confidence_signal=0.0,
                    ),
                )
                for variant in matched_variants:
                    if variant != canonical and variant not in record.aliases:
                        record.aliases.append(variant)
                    if fragment.fragment_id not in record.source_fragment_ids:
                        record.source_fragment_ids.append(fragment.fragment_id)
                    for block_id in fragment.source_block_ids:
                        if block_id not in record.source_block_ids:
                            record.source_block_ids.append(block_id)
                    evidence = f"{fragment.fragment_id}:{variant}"
                    if evidence not in record.evidence:
                        record.evidence.append(evidence)
                    if fragment.heading_path and fragment.heading_path not in record.heading_paths:
                        record.heading_paths.append(list(fragment.heading_path))
            parse_result = (
                None
                if parsed_fragments is None
                else parsed_fragments.get(fragment.fragment_id)
            )
            heuristic_matches = (
                self._extract_parsed_matches(parse_result)
                if parse_result is not None and parse_result.tokens
                else self._extract_heuristic_matches(fragment)
            )
            for heuristic_match in heuristic_matches:
                canonical_surface = self.normalization_service.normalize_surface(
                    heuristic_match.surface,
                    "concept",
                )
                normalization_cluster_id = self.normalization_service.cluster_id_for_surface(
                    heuristic_match.surface,
                    "concept",
                )
                normalized_surface = self._normalize_surface(canonical_surface)
                aggregate_key = normalization_cluster_id or normalized_surface
                if normalized_surface in known_surfaces:
                    continue
                existing_record = aggregated.get(aggregate_key)
                if existing_record is None:
                    record = ConceptCandidateRecord(
                        surface=canonical_surface,
                        normalization_cluster_id=normalization_cluster_id,
                        local_concept_id=self._build_local_concept_id(
                            canonical_surface,
                            heuristic_match.concept_type,
                        ),
                        suggested_concept_id=self._build_auto_concept_id(
                            canonical_surface
                        ),
                        suggested_type=heuristic_match.concept_type,
                        aliases=[],
                        source_fragment_ids=[],
                        source_block_ids=[],
                        evidence=[],
                        roles=[],
                        heading_paths=[],
                        feature_tags=[],
                        first_fragment_index=fragment_index,
                        heading_hit_count=0,
                        body_hit_count=0,
                        confidence_signal=0.0,
                    )
                    aggregated[aggregate_key] = record
                else:
                    record = existing_record
                    if record.first_fragment_index is None:
                        record.first_fragment_index = fragment_index
                    if record.normalization_cluster_id is None:
                        record.normalization_cluster_id = normalization_cluster_id
                alias = self._sanitize_surface(heuristic_match.evidence_surface)
                if (
                    alias
                    and alias != record.surface
                    and alias not in record.aliases
                ):
                    record.aliases.append(alias)
                if (
                    record.suggested_concept_id.startswith("C_AUTO_")
                    and self._heuristic_type_priority(heuristic_match.concept_type)
                    > self._heuristic_type_priority(record.suggested_type)
                ):
                    record.suggested_type = heuristic_match.concept_type
                if fragment.fragment_id not in record.source_fragment_ids:
                    record.source_fragment_ids.append(fragment.fragment_id)
                for block_id in fragment.source_block_ids:
                    if block_id not in record.source_block_ids:
                        record.source_block_ids.append(block_id)
                evidence = f"{fragment.fragment_id}:{heuristic_match.evidence_surface}"
                if evidence not in record.evidence:
                    record.evidence.append(evidence)
                for evidence_tag in heuristic_match.evidence_tags:
                    tagged_evidence = (
                        f"{fragment.fragment_id}:{evidence_tag}:"
                        f"{heuristic_match.evidence_surface}"
                    )
                    if tagged_evidence not in record.evidence:
                        record.evidence.append(tagged_evidence)
                for role in heuristic_match.roles:
                    if role not in record.roles:
                        record.roles.append(role)
                for feature_tag in heuristic_match.evidence_tags:
                    if feature_tag not in record.feature_tags:
                        record.feature_tags.append(feature_tag)
                if "tool" in record.roles and "object" in record.roles:
                    record.roles = [role for role in record.roles if role != "object"]
                if "source:heading" in heuristic_match.evidence_tags:
                    record.heading_hit_count += 1
                else:
                    record.body_hit_count += 1
                record.confidence_signal = max(
                    record.confidence_signal,
                    heuristic_match.confidence,
                )
                for heading_path in ConceptCandidateFeatures.heading_paths_for_match(
                    fragment,
                    heuristic_match.surface,
                    heuristic_match.evidence_surface,
                ):
                    if heading_path not in record.heading_paths:
                        record.heading_paths.append(heading_path)
            for heading_match in self._heading_matches(fragment):
                canonical_surface = self.normalization_service.normalize_surface(
                    heading_match.surface,
                    "concept",
                )
                normalization_cluster_id = self.normalization_service.cluster_id_for_surface(
                    heading_match.surface,
                    "concept",
                )
                normalized_surface = self._normalize_surface(canonical_surface)
                aggregate_key = normalization_cluster_id or normalized_surface
                if normalized_surface in known_surfaces:
                    continue
                record = aggregated.setdefault(
                    aggregate_key,
                    ConceptCandidateRecord(
                        surface=canonical_surface,
                        normalization_cluster_id=normalization_cluster_id,
                        local_concept_id=self._build_local_concept_id(
                            canonical_surface,
                            heading_match.concept_type,
                        ),
                        suggested_concept_id=self._build_auto_concept_id(canonical_surface),
                        suggested_type=heading_match.concept_type,
                        aliases=[],
                        source_fragment_ids=[],
                        source_block_ids=[],
                        evidence=[],
                        roles=[],
                        heading_paths=[],
                        feature_tags=[],
                        first_fragment_index=fragment_index,
                        heading_hit_count=0,
                        body_hit_count=0,
                        confidence_signal=0.0,
                    ),
                )
                if fragment.fragment_id not in record.source_fragment_ids:
                    record.source_fragment_ids.append(fragment.fragment_id)
                for block_id in fragment.source_block_ids:
                    if block_id not in record.source_block_ids:
                        record.source_block_ids.append(block_id)
                if fragment.heading_path and fragment.heading_path not in record.heading_paths:
                    record.heading_paths.append(list(fragment.heading_path))
                heading_evidence = (
                    f"{fragment.fragment_id}:heading_context:{' > '.join(fragment.heading_path)}"
                )
                if heading_evidence not in record.evidence:
                    record.evidence.append(heading_evidence)
                match_evidence = f"{fragment.fragment_id}:heading:{heading_match.evidence_surface}"
                if match_evidence not in record.evidence:
                    record.evidence.append(match_evidence)
                for feature_tag in heading_match.evidence_tags:
                    if feature_tag not in record.feature_tags:
                        record.feature_tags.append(feature_tag)
                record.heading_hit_count += 1
                record.confidence_signal = max(record.confidence_signal, heading_match.confidence)

        candidate_records: list[ConceptCandidateRecord] = []
        for record in aggregated.values():
            probe_candidate = ConceptCandidate(
                candidate_id="",
                surface=record.surface,
                normalization_cluster_id=record.normalization_cluster_id,
                local_concept_id=record.local_concept_id,
                suggested_concept_id=record.suggested_concept_id,
                suggested_type=record.suggested_type,
                aliases=list(record.aliases),
                source_fragment_ids=list(record.source_fragment_ids),
                source_block_ids=list(record.source_block_ids),
                evidence=list(record.evidence),
                roles=list(record.roles),
                heading_paths=[list(path) for path in record.heading_paths],
                occurrence_count=len(record.source_fragment_ids),
                confidence=record.confidence_signal,
            )
            if self._should_exclude_candidate(probe_candidate, fragment_by_id):
                continue
            candidate_records.append(record)

        candidates: list[ConceptCandidate] = []
        for index, record in enumerate(candidate_records, start=1):
            occurrence_count = len(record.source_fragment_ids)
            confidence = min(
                ConceptCandidateFeatures.score_record(
                    suggested_type=record.suggested_type,
                    surface=record.surface,
                    aliases=record.aliases,
                    evidence_count=len(record.evidence),
                    occurrence_count=occurrence_count,
                    heading_path_count=len(record.heading_paths),
                    heading_hit_count=record.heading_hit_count,
                    body_hit_count=record.body_hit_count,
                    roles=record.roles,
                    feature_tags=record.feature_tags,
                    first_fragment_index=record.first_fragment_index,
                )
                + min(record.confidence_signal * 0.12, 0.1),
                0.95,
            )
            candidates.append(
                ConceptCandidate(
                    candidate_id=f"CC-{index:03d}",
                    surface=record.surface,
                    normalization_cluster_id=record.normalization_cluster_id,
                    local_concept_id=record.local_concept_id,
                    suggested_concept_id=record.suggested_concept_id,
                    suggested_type=record.suggested_type,
                    aliases=list(record.aliases),
                    source_fragment_ids=list(record.source_fragment_ids),
                    source_block_ids=list(record.source_block_ids),
                    evidence=list(record.evidence),
                    roles=list(record.roles),
                    heading_paths=[list(path) for path in record.heading_paths],
                    occurrence_count=occurrence_count,
                    confidence=confidence,
                )
            )
        self._assign_candidate_relations(candidates)
        warnings_by_candidate_id = self._build_candidate_warnings(
            candidates,
            analysis_fragments,
            parsed_fragments,
        )
        for candidate in candidates:
            candidate.warnings = list(warnings_by_candidate_id.get(candidate.candidate_id, []))
            feature_tags = self._feature_tags_from_evidence(candidate.evidence)
            candidate.review_priority = ConceptCandidateFeatures.review_priority(
                surface=candidate.surface,
                confidence=candidate.confidence,
                occurrence_count=candidate.occurrence_count,
                heading_hit_count=sum(
                    1 for evidence in candidate.evidence if ":heading:" in evidence
                ),
                body_hit_count=sum(
                    1
                    for evidence in candidate.evidence
                    if ":heading:" not in evidence and ":heading_context:" not in evidence
                ),
                roles=candidate.roles,
                feature_tags=feature_tags,
                warning_count=len(candidate.warnings),
                warning_labels=[warning.warning_label for warning in candidate.warnings],
                parent_candidate_id=candidate.parent_candidate_id,
            )
        self._deprioritize_structural_granularity_candidates(candidates)
        self._deprioritize_child_candidates(candidates)
        return candidates

    @classmethod
    def _deprioritize_structural_granularity_candidates(
        cls, candidates: list[ConceptCandidate]
    ) -> None:
        candidate_by_id = {candidate.candidate_id: candidate for candidate in candidates}

        for candidate in candidates:
            if candidate.candidate_relation != "granularity_of":
                continue
            parent_id = candidate.parent_candidate_id
            if parent_id is None:
                continue
            parent = candidate_by_id.get(parent_id)
            if parent is None:
                continue
            if not cls._candidate_looks_structurally_generic_against_parent(candidate, parent):
                continue
            candidate.review_priority = min(candidate.review_priority, 50)

    @classmethod
    def _candidate_looks_structurally_generic_against_parent(
        cls,
        candidate: ConceptCandidate,
        parent: ConceptCandidate,
    ) -> bool:
        child_surface = cls._normalize_surface(candidate.surface)
        parent_surface = cls._normalize_surface(parent.surface)
        child_feature_tags = set(cls._feature_tags_from_evidence(candidate.evidence))
        parent_feature_tags = set(cls._feature_tags_from_evidence(parent.evidence))
        child_token_count = cls._surface_token_count(candidate.surface)
        parent_token_count = cls._surface_token_count(parent.surface)
        broad_roles = {"object", "context", "topic", "tool"}
        parent_specific_features = {
            "feature:mixed_english_phrase",
            "feature:code_span",
            "feature:file_token",
            "feature:constant_token",
            "source:compound_token",
        }

        signals = 0
        if len(parent_surface) > len(child_surface):
            signals += 1
        if parent_token_count > child_token_count:
            signals += 1
        if child_surface and child_surface in parent_surface and child_surface != parent_surface:
            signals += 1
        if (
            parent_specific_features.intersection(parent_feature_tags)
            and not parent_specific_features.intersection(child_feature_tags)
        ):
            signals += 1
        if (
            "source:token" in child_feature_tags
            and (
                "source:compound_token" in parent_feature_tags
                or "source:chunk" in parent_feature_tags
            )
        ):
            signals += 1
        if candidate.roles and set(candidate.roles).issubset(broad_roles):
            if not parent.roles or len(parent.roles) >= len(candidate.roles):
                signals += 1
        if (
            parent.occurrence_count >= candidate.occurrence_count
            and parent.confidence >= candidate.confidence
        ):
            signals += 1

        return signals >= 3

    @staticmethod
    def _surface_token_count(surface: str) -> int:
        tokens = [token for token in surface.strip().split() if token]
        return len(tokens) if tokens else 1

    @classmethod
    def _deprioritize_child_candidates(cls, candidates: list[ConceptCandidate]) -> None:
        candidate_by_id = {candidate.candidate_id: candidate for candidate in candidates}
        visiting: set[str] = set()

        def enforce(candidate: ConceptCandidate) -> int:
            parent_id = candidate.parent_candidate_id
            if parent_id is None:
                return candidate.review_priority
            if candidate.candidate_id in visiting:
                return candidate.review_priority
            parent = candidate_by_id.get(parent_id)
            if parent is None:
                return candidate.review_priority
            visiting.add(candidate.candidate_id)
            parent_priority = enforce(parent)
            candidate.review_priority = min(
                candidate.review_priority,
                max(0, parent_priority - 10),
            )
            visiting.remove(candidate.candidate_id)
            return candidate.review_priority

        for candidate in candidates:
            enforce(candidate)
