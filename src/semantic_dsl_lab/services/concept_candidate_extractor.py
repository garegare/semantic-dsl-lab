import re
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha1

from semantic_dsl_lab.models.bootstrap import ConceptCandidate, ConceptRole, ConceptSeedEntry
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.parse import ParsedToken, ParseResult
from semantic_dsl_lab.services.concept_candidate_features import ConceptCandidateFeatures
from semantic_dsl_lab.services.normalization_service import NormalizationService


@dataclass
class ConceptCandidateRecord:
    surface: str
    normalization_cluster_id: str | None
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
    confidence_signal: float = 0.0


@dataclass(frozen=True)
class HeuristicConceptMatch:
    surface: str
    concept_type: str
    evidence_surface: str
    roles: tuple[ConceptRole, ...] = ()
    confidence: float = 0.0
    evidence_tags: tuple[str, ...] = ()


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

    def __init__(self, concept_seed_entries: list[ConceptSeedEntry] | None = None) -> None:
        self.concept_seed_entries = concept_seed_entries or []
        self.normalization_service = NormalizationService()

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
        if role == "context":
            return ("context",)
        if role == "subject":
            if any("conditional_subject" == item for item in evidence):
                return ("event_source", "actor")
            return ("actor",)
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

        candidates: list[ConceptCandidate] = []
        for index, record in enumerate(aggregated.values(), start=1):
            occurrence_count = len(record.source_fragment_ids)
            candidates.append(
                ConceptCandidate(
                    candidate_id=f"CC-{index:03d}",
                    surface=record.surface,
                    normalization_cluster_id=record.normalization_cluster_id,
                    suggested_concept_id=record.suggested_concept_id,
                    suggested_type=record.suggested_type,
                    aliases=list(record.aliases),
                    source_fragment_ids=list(record.source_fragment_ids),
                    source_block_ids=list(record.source_block_ids),
                    evidence=list(record.evidence),
                    roles=list(record.roles),
                    heading_paths=[list(path) for path in record.heading_paths],
                    occurrence_count=occurrence_count,
                    confidence=min(
                        ConceptCandidateFeatures.score_record(
                            suggested_type=record.suggested_type,
                            surface=record.surface,
                            aliases=record.aliases,
                            evidence_count=len(record.evidence),
                            occurrence_count=occurrence_count,
                            heading_path_count=len(record.heading_paths),
                            roles=record.roles,
                            feature_tags=record.feature_tags,
                            first_fragment_index=record.first_fragment_index,
                        )
                        + min(record.confidence_signal * 0.12, 0.1),
                        0.95,
                    ),
                )
            )
        return candidates
