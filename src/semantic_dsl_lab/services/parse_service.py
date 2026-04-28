from __future__ import annotations

import re
from importlib import import_module
from typing import Literal

from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.parse import ParsedToken, ParseResult


class ParseService:
    """形態素解析器の置き換え点になる解析 service。"""

    PARTICLES = (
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
    STOPWORDS = {"こと", "ため", "とき", "もの", "場合", "必要", "機能", "状態"}
    CONDITIONAL_CUES = {"場合", "とき", "時", "際"}
    PREDICATE_SUFFIXES = (
        "しないでください",
        "してください",
        "して下さい",
        "しなければならない",
        "する必要があります",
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
    JAPANESE_WORD_RE = re.compile(r"[一-龯ぁ-んァ-ヶーA-Za-z0-9_-]+")
    ENGLISH_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
    NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")

    def __init__(self, backend: Literal["auto", "heuristic", "sudachi"] = "auto") -> None:
        self.backend = backend

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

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

    def _match_particle(self, text: str, index: int) -> str | None:
        for particle in self.PARTICLES:
            if text.startswith(particle, index):
                return particle
        return None

    def _match_predicate(self, text: str, index: int) -> tuple[str, str, list[str]] | None:
        remaining = text[index:]
        for suffix in self.PREDICATE_SUFFIXES:
            suffix_index = remaining.find(suffix)
            if suffix_index <= 0:
                continue
            surface = remaining[: suffix_index + len(suffix)]
            if not self.JAPANESE_WORD_RE.fullmatch(surface):
                continue
            stem = remaining[:suffix_index]
            if not stem:
                continue
            features: list[str] = []
            if "ない" in suffix:
                features.append("negative")
            if "た" in suffix:
                features.append("past")
            if any(cue in suffix for cue in self.CONDITIONAL_CUES):
                features.append("conditional")
            return surface, stem, features
        return None

    def _parse_with_heuristic(self, fragment: AnalysisFragment) -> ParseResult:
        text = fragment.text
        tokens: list[ParsedToken] = []
        index = 0
        token_index = 1

        while index < len(text):
            char = text[index]
            if char.isspace():
                index += 1
                continue
            if char in self.SYMBOLS:
                tokens.append(
                    self._build_token(
                        token_index,
                        char,
                        char,
                        "symbol",
                        index,
                        index + 1,
                    )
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
            word_match = self.JAPANESE_WORD_RE.match(text, index)
            if word_match is not None:
                surface = word_match.group(0)
                tokens.append(
                    self._build_token(
                        token_index,
                        surface,
                        surface,
                        "noun",
                        word_match.start(),
                        word_match.end(),
                        is_stopword=surface in self.STOPWORDS,
                    )
                )
                token_index += 1
                index = word_match.end()
                continue
            tokens.append(
                self._build_token(
                    token_index,
                    char,
                    char,
                    "unknown",
                    index,
                    index + 1,
                )
            )
            token_index += 1
            index += 1

        return ParseResult(
            fragment_id=fragment.fragment_id,
            text=text,
            backend="heuristic",
            tokens=tokens,
            notes=["heuristic tokenizer used"],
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
            tokens.append(
                self._build_token(
                    token_index,
                    morpheme.surface(),
                    lemma,
                    mapped_pos,
                    morpheme.begin(),
                    morpheme.end(),
                    pos_detail=pos_detail,
                    features=features,
                    is_stopword=morpheme.surface() in self.STOPWORDS,
                )
            )

        return ParseResult(
            fragment_id=fragment.fragment_id,
            text=fragment.text,
            backend="sudachi",
            tokens=tokens,
            notes=["sudachi tokenizer used"],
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
