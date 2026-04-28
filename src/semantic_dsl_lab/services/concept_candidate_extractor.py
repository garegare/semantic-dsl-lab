import re
from collections import OrderedDict
from dataclasses import dataclass

from semantic_dsl_lab.models.bootstrap import ConceptCandidate
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.fragment import AnalysisFragment


@dataclass(frozen=True)
class ConceptPhraseSpec:
    canonical: str
    variants: tuple[str, ...]
    concept_id: str
    concept_type: str


@dataclass
class ConceptCandidateRecord:
    surface: str
    suggested_concept_id: str
    suggested_type: str
    aliases: list[str]
    source_fragment_ids: list[str]
    source_block_ids: list[str]
    evidence: list[str]


class ConceptCandidateExtractor:
    """実文から concept 候補を集約する。"""

    PHRASE_SPECS: tuple[ConceptPhraseSpec, ...] = (
        ConceptPhraseSpec(
            canonical="personal access token",
            variants=("personal access token", "パーソナルアクセストークン"),
            concept_id="C_PERSONAL_ACCESS_TOKEN",
            concept_type="entity",
        ),
        ConceptPhraseSpec(
            canonical="API credential",
            variants=("api credential", "api credentials", "API credential", "API credentials"),
            concept_id="C_API_CREDENTIAL",
            concept_type="entity",
        ),
        ConceptPhraseSpec(
            canonical="public repository",
            variants=("public repository", "public repositories", "公開リポジトリ"),
            concept_id="C_PUBLIC_REPOSITORY",
            concept_type="entity",
        ),
        ConceptPhraseSpec(
            canonical="credential",
            variants=("credential", "credentials", "資格情報", "認証情報"),
            concept_id="C_CREDENTIAL",
            concept_type="entity",
        ),
        ConceptPhraseSpec(
            canonical="token",
            variants=("token", "tokens", "トークン"),
            concept_id="C_TOKEN",
            concept_type="entity",
        ),
        ConceptPhraseSpec(
            canonical="secret",
            variants=("secret", "secrets", "シークレット"),
            concept_id="C_SECRET",
            concept_type="entity",
        ),
        ConceptPhraseSpec(
            canonical="repository",
            variants=("repository", "repositories", "リポジトリ"),
            concept_id="C_REPOSITORY",
            concept_type="entity",
        ),
        ConceptPhraseSpec(
            canonical="commit",
            variants=("commit", "commits", "コミット", "コミットする"),
            concept_id="C_COMMIT",
            concept_type="action",
        ),
        ConceptPhraseSpec(
            canonical="revoke",
            variants=("revoke", "revoked", "取り消す", "取り消し", "失効させる"),
            concept_id="C_REVOKE",
            concept_type="action",
        ),
        ConceptPhraseSpec(
            canonical="rotate",
            variants=("rotate", "rotation", "rotate credentials", "ローテーションする"),
            concept_id="C_ROTATE",
            concept_type="action",
        ),
        ConceptPhraseSpec(
            canonical="share",
            variants=("share", "shared", "共有する", "共有し"),
            concept_id="C_SHARE",
            concept_type="action",
        ),
        ConceptPhraseSpec(
            canonical="expose",
            variants=("expose", "exposed", "公開する", "公開し", "露出させる"),
            concept_id="C_EXPOSE",
            concept_type="action",
        ),
        ConceptPhraseSpec(
            canonical="protect",
            variants=("protect", "protected", "保護する", "保護して"),
            concept_id="C_PROTECT",
            concept_type="action",
        ),
        ConceptPhraseSpec(
            canonical="store",
            variants=("store", "stored", "保存する", "格納する"),
            concept_id="C_STORE",
            concept_type="action",
        ),
    )

    @staticmethod
    def _normalize_surface(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @classmethod
    def _matches_variant(cls, text: str, variant: str) -> bool:
        if re.search(r"[A-Za-z]", variant):
            return re.search(rf"(?i)\b{re.escape(variant)}\b", text) is not None
        return variant in text

    def extract(
        self,
        analysis_fragments: list[AnalysisFragment],
        existing_concepts: list[Concept],
    ) -> list[ConceptCandidate]:
        """辞書未収載の surface を候補化する。"""
        known_surfaces = {
            self._normalize_surface(surface)
            for concept in existing_concepts
            for surface in [concept.canonical_name, *concept.aliases]
        }
        aggregated: OrderedDict[str, ConceptCandidateRecord] = OrderedDict()

        for fragment in analysis_fragments:
            for spec in self.PHRASE_SPECS:
                canonical = spec.canonical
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
                    canonical,
                    ConceptCandidateRecord(
                        surface=canonical,
                        suggested_concept_id=spec.concept_id,
                        suggested_type=spec.concept_type,
                        aliases=[],
                        source_fragment_ids=[],
                        source_block_ids=[],
                        evidence=[],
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

        candidates: list[ConceptCandidate] = []
        for index, record in enumerate(aggregated.values(), start=1):
            occurrence_count = len(record.source_fragment_ids)
            candidates.append(
                ConceptCandidate(
                    candidate_id=f"CC-{index:03d}",
                    surface=record.surface,
                    suggested_concept_id=record.suggested_concept_id,
                    suggested_type=record.suggested_type,
                    aliases=list(record.aliases),
                    source_fragment_ids=list(record.source_fragment_ids),
                    source_block_ids=list(record.source_block_ids),
                    evidence=list(record.evidence),
                    confidence=min(0.35 + 0.1 * occurrence_count, 0.75),
                )
            )
        return candidates
