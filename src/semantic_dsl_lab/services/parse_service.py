from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass
from importlib import import_module
from typing import Any, Literal, cast

from semantic_dsl_lab.models.engine_policy import HeuristicRuleSet, RolePatternRule
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.normalization import SurfaceNormalizationRule
from semantic_dsl_lab.models.parse import ParsedChunk, ParsedToken, ParseResult, ShallowRole
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository
from semantic_dsl_lab.repositories.normalization_repository import NormalizationRepository


@dataclass(frozen=True)
class _ChunkSpan:
    chunk: ParsedChunk
    start_index: int
    end_index: int


class ParseService:
    """形態素解析器の置き換え点になる解析 service。"""

    PARTICLES = (
        "について",
        "に対して",
        "として",
        "から",
        "まで",
        "より",
        "には",
        "では",
        "とは",
        "を",
        "が",
        "は",
        "に",
        "へ",
        "で",
        "と",
        "や",
        "の",
        "も",
    )
    SYMBOLS = set("、。,.()[]{}「」『』【】!?:;|/-")
    BASE_STOPWORDS = {"こと", "ため", "とき", "もの", "場合", "必要", "機能", "状態"}
    DISCOURSE_MARKERS = {"これら", "従って", "また", "など", "ください", "きます", "プラクティス"}
    REFERENCE_MARKERS = {
        "詳細",
        "参照",
        "ご覧ください",
        "詳しく",
        "前記",
        "当該",
        "この場合",
        "その場合",
    }
    OBLIGATION_SIGNALS = {"必ず"}
    REFERENCE_PRONOUNS = {"これら", "当該", "この場合", "その場合"}
    SENTENCE_END_FUNCTION_WORDS = {"ください", "きます", "ご覧ください"}
    CHUNK_BOUNDARY_TERMS = DISCOURSE_MARKERS | REFERENCE_MARKERS
    STOPWORDS = BASE_STOPWORDS | DISCOURSE_MARKERS | REFERENCE_MARKERS | OBLIGATION_SIGNALS
    CONDITIONAL_CUES = {"場合", "とき", "時", "際"}
    SAHEN_NOUN_HINTS = {
        "共有",
        "保護",
        "更新",
        "設定",
        "解除",
        "保存",
        "通知",
        "承認",
        "認証",
        "記録",
        "変更",
        "送信",
        "加算",
        "表示",
        "初期化",
        "漏えい",
        "管理",
        "確認",
        "監査",
        "暗号化",
        "作成",
        "検討",
        "使用",
        "利用",
    }
    SU_GODAN_STEM_HINTS = {
        "取り消",
        "呼び出",
        "差し戻",
        "引き渡",
    }
    PREDICATE_SUFFIXES = (
        "することを検討してください",
        "しないでください",
        "してください",
        "して下さい",
        "しなければならない",
        "する必要があります",
        "する必要がある",
        "できます",
        "できる",
        "しました",
        "します",
        "した場合",
        "したとき",
        "した時",
        "した際",
        "された場合",
        "されたとき",
        "された時",
        "された際",
        "した",
        "して",
        "する",
        "される",
        "された",
        "させる",
    )
    PREDICATE_PHRASE_PATTERNS = (
        re.compile(
            r"^(?P<surface>(?P<stem>[一-龯ぁ-んァ-ヶーA-Za-z0-9_.-]+)"
            r"することを検討してください)"
        ),
    )
    JAPANESE_WORD_RE = re.compile(r"[一-龯ぁ-んァ-ヶーA-Za-z0-9_.-]+")
    ENGLISH_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
    NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
    CODE_TOKEN_RE = re.compile(
        r"(?:\.[A-Za-z0-9._-]+|[A-Z][A-Z0-9_]{1,}|[A-Za-z0-9.-]*_[A-Za-z0-9._-]+)"
    )
    URL_TOKEN_RE = re.compile(r"(?:https?://\S+|/[A-Za-z0-9._~/%+-]+)")
    ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9._-]+")
    REFERENCE_LIKE_SURFACES = {
        "詳しくは",
        "参照してください",
        "参照",
        "詳細",
        "詳細については",
        "ご覧ください",
    }
    TOOL_PREDICATES = {"使う", "使用する", "利用する", "用いる"}
    RESULT_CUES = {"対象外", "不要", "無効"}

    def __init__(
        self,
        backend: Literal["auto", "heuristic", "sudachi"] = "auto",
        *,
        heuristic_ruleset: HeuristicRuleSet | None = None,
        role_patterns: list[RolePatternRule] | None = None,
        predicate_normalization_rules: list[SurfaceNormalizationRule] | None = None,
        engine_policy_repository: EnginePolicyRepository | None = None,
        normalization_repository: NormalizationRepository | None = None,
    ) -> None:
        self.backend = backend
        policy_repository = engine_policy_repository or EnginePolicyRepository()
        surface_repository = normalization_repository or NormalizationRepository()
        ruleset = (
            heuristic_ruleset
            if heuristic_ruleset is not None
            else policy_repository.load_heuristic_ruleset()
        )
        self.role_patterns = (
            role_patterns
            if role_patterns is not None
            else policy_repository.load_role_patterns()
        )
        loaded_predicate_rules = (
            predicate_normalization_rules
            if predicate_normalization_rules is not None
            else surface_repository.load_surface_rules()
        )
        self.predicate_normalization_rules = [
            rule for rule in loaded_predicate_rules if rule.kind == "action"
        ]
        self.__class__ = self._build_configured_class(ruleset)

    @classmethod
    def _build_configured_class(cls, ruleset: HeuristicRuleSet) -> type[ParseService]:
        configured = cast(Any, type(f"{cls.__name__}Configured", (cls,), {}))
        configured.PARTICLES = tuple(ruleset.particles)
        configured.SYMBOLS = set(ruleset.symbols)
        configured.DISCOURSE_MARKERS = set(ruleset.discourse_markers)
        configured.REFERENCE_MARKERS = set(ruleset.reference_markers)
        configured.OBLIGATION_SIGNALS = set(ruleset.obligation_signals)
        configured.REFERENCE_PRONOUNS = set(ruleset.reference_pronouns)
        configured.SENTENCE_END_FUNCTION_WORDS = set(ruleset.sentence_end_function_words)
        configured.CHUNK_BOUNDARY_TERMS = (
            configured.DISCOURSE_MARKERS | configured.REFERENCE_MARKERS
        )
        configured.STOPWORDS = set(ruleset.stopwords)
        configured.CONDITIONAL_CUES = set(ruleset.condition_cues)
        configured.SAHEN_NOUN_HINTS = set(ruleset.sahen_noun_hints)
        configured.SU_GODAN_STEM_HINTS = set(ruleset.su_godan_stem_hints)
        configured.PREDICATE_SUFFIXES = tuple(ruleset.predicate_suffixes)
        configured.TOOL_PREDICATES = set(ruleset.tool_predicates)
        configured.RESULT_CUES = set(ruleset.result_cues)
        return cast(type[ParseService], configured)

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @staticmethod
    def _dedupe(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))

    @classmethod
    def _is_ascii_like(cls, text: str) -> bool:
        return bool(text) and cls.ASCII_TOKEN_RE.fullmatch(text) is not None

    def _token_backend(self) -> str:
        if self.backend == "heuristic":
            return "heuristic"
        if self.backend == "sudachi":
            return "sudachi"
        try:
            import_module("sudachipy")
            return "sudachi"
        except ModuleNotFoundError:
            return "heuristic"

    def _build_token(
        self,
        token_index: int,
        surface: str,
        lemma: str,
        pos: str,
        char_start: int,
        char_end: int,
        *,
        pos_detail: str = "",
        features: list[str] | None = None,
        is_stopword: bool = False,
    ) -> ParsedToken:
        return ParsedToken(
            token_id=f"T-{token_index:03d}",
            surface=surface,
            lemma=lemma,
            normalized=self._normalize(lemma or surface),
            pos=pos,
            pos_detail=pos_detail,
            char_start=char_start,
            char_end=char_end,
            features=list(features or []),
            is_stopword=is_stopword,
        )

    @staticmethod
    def _gap_is_only_spacing(text: str, left: ParsedToken, right: ParsedToken) -> bool:
        gap = text[left.char_end : right.char_start]
        return gap.strip() == ""

    @staticmethod
    def _boundary_char(text: str, index: int) -> str:
        if index >= len(text):
            return ""
        return text[index]

    def _is_boundary(self, text: str, index: int) -> bool:
        if index >= len(text):
            return True
        char = text[index]
        return (
            char.isspace()
            or char in self.SYMBOLS
            or self._match_particle(text, index) is not None
        )

    @classmethod
    def _special_surface_features(cls, surface: str) -> list[str]:
        features: list[str] = []
        if surface in cls.DISCOURSE_MARKERS:
            features.append("discourse_marker")
        if surface in cls.REFERENCE_MARKERS:
            features.append("reference_marker")
        if surface in cls.REFERENCE_PRONOUNS:
            features.append("reference_pronoun")
        if surface in cls.OBLIGATION_SIGNALS:
            features.append("obligation_signal")
        if surface in cls.SENTENCE_END_FUNCTION_WORDS:
            features.append("sentence_end_function")
        if surface in cls.CHUNK_BOUNDARY_TERMS:
            features.append("chunk_boundary")
        return cls._dedupe(features)

    def _match_special_term(self, text: str, index: int) -> str | None:
        for surface in sorted(self.STOPWORDS, key=len, reverse=True):
            end_index = index + len(surface)
            if not text.startswith(surface, index):
                continue
            if (
                self._is_boundary(text, end_index)
                or self._match_special_term(text, end_index) is not None
            ):
                return surface
        return None

    def _match_particle(self, text: str, index: int) -> str | None:
        for particle in self.PARTICLES:
            if text.startswith(particle, index):
                return particle
        return None

    def _match_nonpredicate_term(self, text: str, index: int) -> str | None:
        if not self.JAPANESE_WORD_RE.match(text[index]):
            return None
        end = index
        while end < len(text):
            if end > index and self._match_special_term(text, end) is not None:
                break
            char = text[end]
            if char.isspace() or char in self.SYMBOLS:
                break
            if end > index and self._match_particle(text, end) is not None:
                break
            if not self.JAPANESE_WORD_RE.match(char):
                break
            end += 1
        if end == index:
            return None
        return text[index:end]

    @classmethod
    def _looks_like_sahen_noun(cls, stem: str) -> bool:
        if stem in cls.SAHEN_NOUN_HINTS:
            return True
        if re.fullmatch(r"[A-Za-z0-9_.-]+", stem):
            return True
        return bool(re.fullmatch(r"[一-龯ァ-ヶー]{2,24}", stem))

    @classmethod
    def _normalize_predicate_lemma(cls, stem: str, suffix: str) -> tuple[str, list[str]]:
        features: list[str] = []
        if "ない" in suffix:
            features.append("negative")
        if "た" in suffix:
            features.append("past")
        if any(cue in suffix for cue in cls.CONDITIONAL_CUES):
            features.append("conditional")

        if stem in cls.SU_GODAN_STEM_HINTS:
            normalized = f"{stem}す"
        elif cls._looks_like_sahen_noun(stem):
            normalized = stem if stem.endswith("する") else f"{stem}する"
            features.append("sahen")
        else:
            normalized = stem
        features.append(f"normalized_predicate:{normalized}")
        return normalized, cls._dedupe(features)

    def _match_predicate(self, text: str, index: int) -> tuple[str, str, list[str]] | None:
        remaining = text[index:]
        for signal in self.OBLIGATION_SIGNALS:
            if remaining.startswith(signal):
                nested = self._match_predicate(text, index + len(signal))
                if nested is not None:
                    surface, lemma, features = nested
                    return (
                        f"{signal}{surface}",
                        lemma,
                        self._dedupe([*features, "obligation_signal"]),
                    )

        for pattern in self.PREDICATE_PHRASE_PATTERNS:
            match = pattern.match(remaining)
            if match is None:
                continue
            surface = match.group("surface")
            if not self._is_boundary(text, index + len(surface)):
                continue
            lemma, features = self._normalize_predicate_lemma(
                match.group("stem"),
                "することを検討してください",
            )
            return surface, lemma, features

        for rule in self.predicate_normalization_rules:
            surface = rule.surface
            lemma = rule.normalized
            allow_continuation = (
                surface.endswith("て")
                and index + len(surface) < len(text)
                and (lemma in self.TOOL_PREDICATES or lemma == "除く")
            )
            if remaining.startswith(surface) and (
                self._is_boundary(text, index + len(surface)) or allow_continuation
            ):
                features = ["normalized_predicate:" + lemma]
                if "た" in surface:
                    features.append("past")
                return surface, lemma, self._dedupe(features)

        for suffix in self.PREDICATE_SUFFIXES:
            suffix_index = remaining.find(suffix)
            if suffix_index <= 0:
                continue
            surface = remaining[: suffix_index + len(suffix)]
            if not self.JAPANESE_WORD_RE.fullmatch(surface):
                continue
            if not self._is_boundary(text, index + len(surface)):
                continue
            stem = remaining[:suffix_index]
            if not stem:
                continue
            if any(particle in stem for particle in self.PARTICLES):
                continue
            lemma, features = self._normalize_predicate_lemma(stem, suffix)
            return surface, lemma, features
        return None

    def _tokenize_heuristic(self, fragment: AnalysisFragment) -> list[ParsedToken]:
        text = fragment.text
        tokens: list[ParsedToken] = []
        index = 0
        token_index = 1

        while index < len(text):
            char = text[index]
            if char.isspace():
                index += 1
                continue

            url_match = self.URL_TOKEN_RE.match(text, index)
            if url_match is not None:
                surface = url_match.group(0)
                tokens.append(
                    self._build_token(
                        token_index,
                        surface,
                        surface,
                        "code",
                        url_match.start(),
                        url_match.end(),
                        features=["url_derived", "code_span"],
                    )
                )
                token_index += 1
                index = url_match.end()
                continue

            code_match = self.CODE_TOKEN_RE.match(text, index)
            if code_match is not None:
                surface = code_match.group(0)
                features = ["code_span"]
                if surface.isupper():
                    features.append("uppercase")
                if surface.startswith("."):
                    features.append("file_token")
                if "_" in surface and surface.upper() == surface:
                    features.append("constant_token")
                tokens.append(
                    self._build_token(
                        token_index,
                        surface,
                        surface,
                        "code",
                        code_match.start(),
                        code_match.end(),
                        features=features,
                    )
                )
                token_index += 1
                index = code_match.end()
                continue

            if char in self.SYMBOLS:
                tokens.append(
                    self._build_token(token_index, char, char, "symbol", index, index + 1)
                )
                token_index += 1
                index += 1
                continue

            particle = self._match_particle(text, index)
            if particle is not None:
                tokens.append(
                    self._build_token(
                        token_index,
                        particle,
                        particle,
                        "particle",
                        index,
                        index + len(particle),
                    )
                )
                token_index += 1
                index += len(particle)
                continue

            special_term = self._match_special_term(text, index)
            if special_term is not None:
                tokens.append(
                    self._build_token(
                        token_index,
                        special_term,
                        special_term,
                        "other",
                        index,
                        index + len(special_term),
                        features=self._special_surface_features(special_term),
                        is_stopword=True,
                    )
                )
                token_index += 1
                index += len(special_term)
                continue

            predicate = self._match_predicate(text, index)
            if predicate is not None:
                surface, lemma, features = predicate
                tokens.append(
                    self._build_token(
                        token_index,
                        surface,
                        lemma,
                        "verb",
                        index,
                        index + len(surface),
                        features=features,
                    )
                )
                token_index += 1
                index += len(surface)
                continue

            english_match = self.ENGLISH_WORD_RE.match(text, index)
            if english_match is not None:
                surface = english_match.group(0)
                tokens.append(
                    self._build_token(
                        token_index,
                        surface,
                        surface.lower(),
                        "noun",
                        english_match.start(),
                        english_match.end(),
                        features=(["mixed_english_token"] if re.search(r"[A-Z]", surface) else []),
                    )
                )
                token_index += 1
                index = english_match.end()
                continue

            number_match = self.NUMBER_RE.match(text, index)
            if number_match is not None:
                surface = number_match.group(0)
                tokens.append(
                    self._build_token(
                        token_index,
                        surface,
                        surface,
                        "number",
                        number_match.start(),
                        number_match.end(),
                    )
                )
                token_index += 1
                index = number_match.end()
                continue

            term_surface = self._match_nonpredicate_term(text, index)
            if term_surface is not None:
                tokens.append(
                    self._build_token(
                        token_index,
                        term_surface,
                        term_surface,
                        "noun",
                        index,
                        index + len(term_surface),
                        features=self._special_surface_features(term_surface),
                        is_stopword=term_surface in self.STOPWORDS,
                    )
                )
                token_index += 1
                index += len(term_surface)
                continue

            tokens.append(
                self._build_token(token_index, char, char, "unknown", index, index + 1)
            )
            token_index += 1
            index += 1

        return tokens

    def _chunk_joiner(self, left: ParsedToken, right: ParsedToken, gap: str) -> str:
        if not gap:
            return ""
        if gap.strip() == "":
            return " "
        return gap

    def _build_chunk_surface(self, text: str, chunk_tokens: list[ParsedToken]) -> str:
        parts = [chunk_tokens[0].surface]
        for left, right in zip(chunk_tokens, chunk_tokens[1:], strict=False):
            gap = text[left.char_end : right.char_start]
            parts.append(self._chunk_joiner(left, right, gap))
            parts.append(right.surface)
        return "".join(parts)

    def _is_chunk_candidate_token(self, token: ParsedToken) -> bool:
        if token.is_stopword:
            return False
        if "url_derived" in token.features:
            return False
        return token.pos in {"noun", "proper_noun", "number", "code"}

    def _score_chunk(
        self,
        fragment: AnalysisFragment,
        chunk_tokens: list[ParsedToken],
        chunk_type: str,
        surface: str,
        lemma: str,
        chunk_features: list[str],
    ) -> float:
        score = 0.35
        if len(chunk_tokens) > 1:
            score += 0.2
        if chunk_type == "predicate":
            score += 0.2
            if lemma != surface:
                score += 0.3
        if chunk_type == "code" or any("code_span" in token.features for token in chunk_tokens):
            score += 0.2
        if any("uppercase" in token.features for token in chunk_tokens):
            score += 0.2
        if "file_token" in chunk_features or "constant_token" in chunk_features:
            score += 0.18
        if "mixed_english_phrase" in chunk_features:
            score += 0.08
        if len(chunk_tokens) == 1 and len(surface) <= 2 and not self._is_ascii_like(surface):
            score -= 0.1
        if any(token.is_stopword for token in chunk_tokens):
            score -= 0.3
        if any("url_derived" in token.features for token in chunk_tokens):
            score -= 0.5
        if "discourse_neighbor" in chunk_features:
            score -= 0.08
        if "reference_neighbor" in chunk_features:
            score -= 0.12
        if "url_neighbor" in chunk_features:
            score -= 0.18
        if "sentence_end_neighbor" in chunk_features:
            score -= 0.08
        if any(reference in surface for reference in self.REFERENCE_LIKE_SURFACES):
            score -= 0.5
        if fragment.heading_path:
            heading_text = " ".join(fragment.heading_path)
            if surface and surface in heading_text:
                score += 0.2
        return max(0.0, min(score, 1.0))

    def _build_chunks(
        self,
        fragment: AnalysisFragment,
        tokens: list[ParsedToken],
    ) -> list[_ChunkSpan]:
        spans: list[_ChunkSpan] = []
        chunk_index = 1

        for token_index, token in enumerate(tokens):
            if token.pos != "verb":
                continue
            score = self._score_chunk(
                fragment,
                [token],
                "predicate",
                token.surface,
                token.lemma,
                list(token.features),
            )
            spans.append(
                _ChunkSpan(
                    chunk=ParsedChunk(
                        chunk_id=f"CH-{chunk_index:03d}",
                        surface=token.surface,
                        lemma=token.lemma,
                        normalized=self._normalize(token.lemma or token.surface),
                        chunk_type="predicate",
                        token_ids=[token.token_id],
                        char_start=token.char_start,
                        char_end=token.char_end,
                        score=score,
                        features=list(token.features),
                    ),
                    start_index=token_index,
                    end_index=token_index,
                )
            )
            chunk_index += 1

        index = 0
        while index < len(tokens):
            token = tokens[index]
            if not self._is_chunk_candidate_token(token):
                index += 1
                continue

            chunk_tokens = [token]
            end_index = index
            while end_index + 1 < len(tokens):
                next_token = tokens[end_index + 1]
                if not self._is_chunk_candidate_token(next_token):
                    break
                if not self._gap_is_only_spacing(fragment.text, tokens[end_index], next_token):
                    break
                chunk_tokens.append(next_token)
                end_index += 1
            chunk_surface = self._build_chunk_surface(fragment.text, chunk_tokens)
            chunk_type: Literal["noun_chunk", "code"] = (
                "code" if all(token.pos == "code" for token in chunk_tokens) else "noun_chunk"
            )
            chunk_features = self._dedupe(
                [feature for candidate in chunk_tokens for feature in candidate.features]
            )
            if (
                len(chunk_tokens) > 1
                and all(
                    token.pos == "noun" and self._is_ascii_like(token.surface)
                    for token in chunk_tokens
                )
            ):
                chunk_features.append("mixed_english_phrase")
            previous_neighbor: ParsedToken | None = tokens[index - 1] if index > 0 else None
            next_neighbor: ParsedToken | None = (
                tokens[end_index + 1] if end_index + 1 < len(tokens) else None
            )
            adjacent_features = {
                feature
                for candidate in (previous_neighbor, next_neighbor)
                if candidate is not None
                for feature in candidate.features
            }
            if "discourse_marker" in adjacent_features:
                chunk_features.append("discourse_neighbor")
            if "reference_marker" in adjacent_features or "reference_pronoun" in adjacent_features:
                chunk_features.append("reference_neighbor")
            if "url_derived" in adjacent_features:
                chunk_features.append("url_neighbor")
            if "sentence_end_function" in adjacent_features:
                chunk_features.append("sentence_end_neighbor")
            chunk_features = self._dedupe(chunk_features)

            spans.append(
                _ChunkSpan(
                    chunk=ParsedChunk(
                        chunk_id=f"CH-{chunk_index:03d}",
                        surface=chunk_surface,
                        lemma=chunk_surface,
                        normalized=self._normalize(chunk_surface),
                        chunk_type=chunk_type,
                        token_ids=[candidate.token_id for candidate in chunk_tokens],
                        char_start=chunk_tokens[0].char_start,
                        char_end=chunk_tokens[-1].char_end,
                        score=self._score_chunk(
                            fragment,
                            chunk_tokens,
                            chunk_type,
                            chunk_surface,
                            chunk_surface,
                            chunk_features,
                        ),
                        features=chunk_features,
                    ),
                    start_index=index,
                    end_index=end_index,
                )
            )
            chunk_index += 1
            index += 1

        spans.sort(key=lambda span: (span.chunk.char_start, span.chunk.char_end, span.start_index))
        return spans

    def _next_predicate(
        self,
        chunks: list[_ChunkSpan],
        start_index: int,
    ) -> _ChunkSpan | None:
        for chunk in chunks:
            if chunk.start_index <= start_index:
                continue
            if chunk.chunk.chunk_type == "predicate":
                return chunk
            if chunk.start_index > start_index + 6:
                break
        return None

    def _first_chunk_after_particle(
        self,
        chunks: list[_ChunkSpan],
        token_index: int,
    ) -> _ChunkSpan | None:
        for chunk in chunks:
            if chunk.start_index <= token_index:
                continue
            if chunk.chunk.chunk_type in {"noun_chunk", "code"}:
                return chunk
            if chunk.start_index > token_index + 4:
                break
        return None

    def _reference_context_chunk(
        self,
        chunks: list[_ChunkSpan],
        start_index: int,
    ) -> _ChunkSpan | None:
        for chunk in chunks:
            if chunk.start_index < start_index:
                continue
            if chunk.chunk.chunk_type in {"noun_chunk", "code"}:
                return chunk
            if chunk.start_index > start_index + 3:
                break
        return None

    def _build_role(
        self,
        role_index: int,
        role: str,
        chunk: ParsedChunk,
        *,
        confidence: float,
        evidence: list[str],
    ) -> ShallowRole:
        return ShallowRole(
            role_id=f"SR-{role_index:03d}",
            role=role,  # type: ignore[arg-type]
            surface=chunk.surface,
            lemma=chunk.lemma,
            source_chunk_id=chunk.chunk_id,
            source_token_ids=list(chunk.token_ids),
            char_start=chunk.char_start,
            char_end=chunk.char_end,
            confidence=max(0.0, min(confidence, 1.0)),
            evidence=self._dedupe(evidence),
        )

    def _build_shallow_roles(
        self,
        tokens: list[ParsedToken],
        chunks: list[_ChunkSpan],
    ) -> list[ShallowRole]:
        role_map: OrderedDict[tuple[str, str, int, int], ShallowRole] = OrderedDict()
        role_index = 1

        def register(role: str, chunk: ParsedChunk, confidence: float, evidence: list[str]) -> None:
            nonlocal role_index
            key = (role, chunk.chunk_id, chunk.char_start, chunk.char_end)
            existing = role_map.get(key)
            candidate = self._build_role(
                role_index,
                role,
                chunk,
                confidence=confidence,
                evidence=evidence,
            )
            if existing is None or candidate.confidence > existing.confidence:
                role_map[key] = candidate
            role_index += 1

        for span in chunks:
            if span.chunk.chunk_type != "predicate":
                continue
            register(
                "event" if "conditional" in span.chunk.features else "action",
                span.chunk,
                confidence=0.55 + span.chunk.score * 0.35,
                evidence=[
                    "predicate_chunk",
                    span.chunk.features[-1] if span.chunk.features else "",
                ],
            )

        for token_index, token in enumerate(tokens):
            if (
                "reference_marker" not in token.features
                and "reference_pronoun" not in token.features
            ):
                continue
            reference_chunk = self._reference_context_chunk(chunks, token_index + 1)
            if reference_chunk is None:
                continue
            register(
                "context",
                reference_chunk.chunk,
                confidence=0.54 + reference_chunk.chunk.score * 0.18,
                evidence=[f"reference:{token.surface}", "reference_neighbor"],
            )

        for span in chunks:
            if span.chunk.chunk_type not in {"noun_chunk", "code"}:
                continue
            reference_markers = sorted(
                self.REFERENCE_MARKERS | self.REFERENCE_PRONOUNS,
                key=len,
                reverse=True,
            )
            reference_prefix = next(
                (
                    marker
                    for marker in reference_markers
                    if span.chunk.surface.startswith(marker) and span.chunk.surface != marker
                ),
                None,
            )
            if reference_prefix is None:
                continue
            register(
                "context",
                span.chunk,
                confidence=0.52 + span.chunk.score * 0.18,
                evidence=[f"reference_prefix:{reference_prefix}", "reference_compound"],
            )

        for span in chunks:
            if span.chunk.chunk_type not in {"noun_chunk", "code"}:
                continue
            particle_index = span.end_index + 1
            if particle_index >= len(tokens) or tokens[particle_index].pos != "particle":
                continue
            particle = tokens[particle_index].surface
            next_predicate = self._next_predicate(chunks, particle_index)

            if next_predicate is not None:
                for pattern in self.role_patterns:
                    if pattern.particle != particle:
                        continue
                    if (
                        pattern.next_predicates
                        and next_predicate.chunk.lemma not in set(pattern.next_predicates)
                    ):
                        continue
                    register(
                        pattern.role,
                        span.chunk,
                        confidence=pattern.confidence + span.chunk.score * 0.2,
                        evidence=[pattern.evidence, f"predicate:{next_predicate.chunk.lemma}"],
                    )
                    break
            if particle in {"が", "は"}:
                confidence = 0.58 + span.chunk.score * 0.2
                evidence = [f"particle:{particle}"]
                result_chunk = self._first_chunk_after_particle(chunks, particle_index)
                if result_chunk is not None and result_chunk.chunk.surface in self.RESULT_CUES:
                    evidence.append("pattern:Xは対象外")
                if next_predicate is not None and "conditional" in next_predicate.chunk.features:
                    evidence.append("conditional_subject")
                register("subject", span.chunk, confidence=confidence, evidence=evidence)
                if next_predicate is not None and "conditional" in next_predicate.chunk.features:
                    register(
                        "event",
                        next_predicate.chunk,
                        confidence=0.72 + next_predicate.chunk.score * 0.2,
                        evidence=["pattern:XがYした場合", f"subject:{span.chunk.surface}"],
                    )
                if result_chunk is not None and result_chunk.chunk.surface in self.RESULT_CUES:
                    register(
                        "result",
                        result_chunk.chunk,
                        confidence=0.72 + result_chunk.chunk.score * 0.2,
                        evidence=["pattern:Xは対象外", f"subject:{span.chunk.surface}"],
                    )

        return list(role_map.values())

    def _postprocess_tokens(
        self,
        fragment: AnalysisFragment,
        backend: str,
        tokens: list[ParsedToken],
        notes: list[str],
    ) -> ParseResult:
        chunk_spans = self._build_chunks(fragment, tokens)
        shallow_roles = self._build_shallow_roles(tokens, chunk_spans)
        return ParseResult(
            fragment_id=fragment.fragment_id,
            text=fragment.text,
            backend=backend,
            tokens=tokens,
            chunks=[span.chunk for span in chunk_spans],
            shallow_roles=shallow_roles,
            notes=notes,
        )

    def _parse_with_heuristic(self, fragment: AnalysisFragment) -> ParseResult:
        tokens = self._tokenize_heuristic(fragment)
        return self._postprocess_tokens(
            fragment,
            "heuristic",
            tokens,
            notes=["heuristic tokenizer used", "heuristic chunk and shallow role extraction used"],
        )

    def _parse_with_sudachi(self, fragment: AnalysisFragment) -> ParseResult:
        sudachipy = import_module("sudachipy")
        dictionary = sudachipy.Dictionary()
        tokenizer = dictionary.create()
        split_mode = sudachipy.Tokenizer.SplitMode.C
        morphemes = tokenizer.tokenize(fragment.text, split_mode)
        tokens: list[ParsedToken] = []

        for token_index, morpheme in enumerate(morphemes, start=1):
            pos = morpheme.part_of_speech()
            major_pos = pos[0]
            pos_detail = "/".join(part for part in pos[1:4] if part != "*")
            mapped_pos = {
                "名詞": "noun",
                "動詞": "verb",
                "形容詞": "adjective",
                "副詞": "adverb",
                "助詞": "particle",
                "助動詞": "auxiliary",
                "補助記号": "symbol",
                "記号": "symbol",
                "接頭辞": "prefix",
                "接尾辞": "suffix",
            }.get(major_pos, "other")
            features: list[str] = []
            if "サ変可能" in pos_detail:
                features.append("sahen")
            lemma = morpheme.dictionary_form()
            if lemma == "*":
                lemma = morpheme.surface()
            if mapped_pos == "verb" and "連用形" in pos_detail:
                features.append("continuative")
            if mapped_pos == "verb":
                features.append(f"normalized_predicate:{lemma}")
            if morpheme.surface().isupper():
                features.append("uppercase")
            if re.fullmatch(self.CODE_TOKEN_RE, morpheme.surface()) is not None:
                features.append("code_span")
                if morpheme.surface().startswith("."):
                    features.append("file_token")
                if "_" in morpheme.surface() and morpheme.surface().upper() == morpheme.surface():
                    features.append("constant_token")
                if mapped_pos == "noun":
                    mapped_pos = "code"
            features.extend(self._special_surface_features(morpheme.surface()))
            tokens.append(
                self._build_token(
                    token_index,
                    morpheme.surface(),
                    lemma,
                    mapped_pos,
                    morpheme.begin(),
                    morpheme.end(),
                    pos_detail=pos_detail,
                    features=self._dedupe(features),
                    is_stopword=morpheme.surface() in self.STOPWORDS,
                )
            )

        return self._postprocess_tokens(
            fragment,
            "sudachi",
            tokens,
            notes=[
                "sudachi tokenizer used",
                "heuristic chunk and shallow role extraction layered on sudachi tokens",
            ],
        )

    def parse(self, fragment: AnalysisFragment) -> ParseResult:
        """fragment を形態素解析し、利用可能な backend で結果を返す。"""
        backend = self._token_backend()
        if backend == "sudachi":
            try:
                return self._parse_with_sudachi(fragment)
            except ModuleNotFoundError:
                if self.backend == "sudachi":
                    raise
        return self._parse_with_heuristic(fragment)
