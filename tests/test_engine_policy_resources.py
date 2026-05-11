from semantic_dsl_lab.models.engine_policy import (
    CandidateExtractionPolicy,
    CandidateExtractionStopwords,
    ClauseSplitBoundarySpec,
    ClauseSplitRuleSet,
    HeuristicRuleSet,
    RolePatternRule,
    SimilarityPolicy,
    SimilarityRelationThresholds,
    SimilarityScoreWeights,
)
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.normalization import SurfaceNormalizationRule
from semantic_dsl_lab.models.profile import BaseProfile, DocumentProfile
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository
from semantic_dsl_lab.repositories.normalization_repository import NormalizationRepository
from semantic_dsl_lab.services.candidate_similarity_service import CandidateSimilarityService
from semantic_dsl_lab.services.concept_candidate_extractor import ConceptCandidateExtractor
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.parse_service import ParseService
from tests.test_candidate_similarity_service import _concept_candidate


def _fragment(text: str) -> AnalysisFragment:
    return AnalysisFragment(
        fragment_id="AF-001",
        source_ref="S1",
        text=text,
        raw_fragment_ids=["F-001"],
        source_block_ids=["B-001"],
    )


def test_default_engine_policy_resources_load() -> None:
    engine_repository = EnginePolicyRepository()
    normalization_repository = NormalizationRepository()

    assert engine_repository.load_heuristic_ruleset().particles
    assert engine_repository.load_role_patterns()
    assert engine_repository.load_clause_split_ruleset().boundary_specs
    assert engine_repository.load_similarity_policy().generic_context_surfaces
    assert engine_repository.load_candidate_extraction_policy().action_pattern
    assert normalization_repository.load_surface_rules()


def test_parse_service_accepts_custom_ruleset_and_surface_normalization() -> None:
    ruleset = HeuristicRuleSet(
        particles=["を", "が", "は", "に"],
        symbols=["。"],
        stopwords=[],
        discourse_markers=[],
        reference_markers=[],
        reference_pronouns=[],
        obligation_signals=[],
        sentence_end_function_words=[],
        condition_cues=[],
        sahen_noun_hints=["送信"],
        su_godan_stem_hints=[],
        predicate_suffixes=["して"],
        tool_predicates=[],
        result_cues=[],
    )
    result = ParseService(
        backend="heuristic",
        heuristic_ruleset=ruleset,
        role_patterns=[RolePatternRule(particle="を", role="object", confidence=0.9, evidence="x")],
        predicate_normalization_rules=[
            SurfaceNormalizationRule(surface="送って", normalized="送る", kind="action")
        ],
    ).parse(_fragment("通知を送って。"))

    assert any(token.surface == "送って" and token.lemma == "送る" for token in result.tokens)
    assert any(role.role == "object" and role.surface == "通知" for role in result.shallow_roles)


def test_parse_service_ignores_result_surface_normalization_rules() -> None:
    ruleset = HeuristicRuleSet(
        particles=["を", "が", "は", "に"],
        symbols=["。"],
        stopwords=[],
        discourse_markers=[],
        reference_markers=[],
        reference_pronouns=[],
        obligation_signals=[],
        sentence_end_function_words=[],
        condition_cues=[],
        sahen_noun_hints=[],
        su_godan_stem_hints=[],
        predicate_suffixes=[],
        tool_predicates=[],
        result_cues=[],
    )
    result = ParseService(
        backend="heuristic",
        heuristic_ruleset=ruleset,
        role_patterns=[],
        predicate_normalization_rules=[
            SurfaceNormalizationRule(surface="対象外", normalized="除外結果", kind="result")
        ],
    ).parse(_fragment("対象外。"))

    assert all(token.lemma != "除外結果" for token in result.tokens)
    assert all(token.pos != "verb" for token in result.tokens if token.surface == "対象外")


def test_parse_service_accepts_empty_injected_rule_lists_without_fallback() -> None:
    ruleset = HeuristicRuleSet(
        particles=["を", "。"],
        symbols=["。"],
        stopwords=[],
        discourse_markers=[],
        reference_markers=[],
        reference_pronouns=[],
        obligation_signals=[],
        sentence_end_function_words=[],
        condition_cues=[],
        sahen_noun_hints=[],
        su_godan_stem_hints=[],
        predicate_suffixes=[],
        tool_predicates=[],
        result_cues=[],
    )
    result = ParseService(
        backend="heuristic",
        heuristic_ruleset=ruleset,
        role_patterns=[],
        predicate_normalization_rules=[],
    ).parse(_fragment("通知を送って。"))

    assert all(role.role != "object" for role in result.shallow_roles)
    assert all(token.lemma != "送る" for token in result.tokens)


def test_fragment_service_accepts_custom_clause_split_ruleset() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text="通知する。ただし除外する。",
    )
    raw_fragments, _analysis_fragments = FragmentService(
        clause_split_ruleset=ClauseSplitRuleSet(
            fragmentable_block_types=["paragraph", "unknown"],
            supported_fragment_effects=["split_as_exception"],
            condition_tail_pattern="^$",
            state_tail_pattern="^$",
            exception_tail_pattern="^$",
            exclusion_tail_pattern="^$",
            unit_start_pattern="^ただし",
            condition_head_pattern="^$",
            boundary_specs=[
                ClauseSplitBoundarySpec(
                    rule_id="HX-CUSTOM",
                    effect="split_as_exception",
                    suppression_effect="split_as_exception",
                    pattern="。(?=ただし)",
                    priority=10,
                    confidence=0.9,
                    boundary_mode="end",
                )
            ],
        )
    ).create_fragments(
        parse_result=parse_result,
        base_profile=BaseProfile(profile_id="base", rules=[]),
        document_profile=DocumentProfile(profile_id="doc", extends="base", rules=[]),
    )

    assert [fragment.text for fragment in raw_fragments] == ["通知する。", "ただし除外する。"]


def test_candidate_similarity_service_accepts_custom_policy() -> None:
    policy = SimilarityPolicy(
        generic_context_surfaces=["credential"],
        short_generic_surfaces=["credential"],
        role_conflict_types=[],
        action_alias_suffixes=[],
        partial_relation_types=["part_of", "subspan_of", "granularity_of"],
        score_weights=SimilarityScoreWeights(
            same_cluster=0.5,
            same_normalized_surface=0.4,
            same_canonical_surface=0.4,
            alias_overlap=0.3,
            containment=0.25,
            token_overlap_high=0.2,
            token_overlap_medium=0.12,
            same_roles=0.15,
            same_suggested_type=0.15,
            same_heading_path=0.1,
            same_fragment=0.1,
            same_source_block=0.06,
            type_conflict_penalty=0.3,
            type_mismatch_penalty=0.2,
            reference_warning_penalty=0.2,
            generic_surface_penalty=0.4,
        ),
        relation_thresholds=SimilarityRelationThresholds(
            graph_link_min=0.25,
            token_overlap_high=0.5,
            token_overlap_medium=0.34,
            type_mismatch_review=0.55,
            type_conflict_review=0.6,
            needs_ai_review=0.48,
            same_heading_context=0.18,
            related_context=0.25,
        ),
    )
    similarity = CandidateSimilarityService(similarity_policy=policy).build_concept_similarities(
        [
            _concept_candidate("CC-001", "credential"),
            _concept_candidate("CC-002", "API credential"),
        ]
    )[0]

    assert "generic_surface_penalty" in similarity.reasons


def test_concept_candidate_extractor_accepts_custom_policy() -> None:
    policy = CandidateExtractionPolicy(
        stopwords=CandidateExtractionStopwords(
            english=["vault"],
            japanese=["こと"],
        ),
        generic_function_surfaces=[],
        discourse_marker_surfaces=[],
        reference_pronoun_surfaces=[],
        low_value_context_surfaces=[],
        conditional_cues=["場合"],
        action_suffixes=["してください", "する"],
        action_pattern=(
            "(?:^|[\\s、。・,:;()\\[\\]{}]|[をがはにへでと])"
            "(?P<surface>[A-Za-z][A-Za-z0-9_-]*)"
            "(?P<suffix>してください|する)"
        ),
        entity_context_pattern=(
            "(?:^|[\\s、。・,:;()\\[\\]{}])"
            "(?P<surface>[A-Za-z][A-Za-z0-9_-]*)\\s*(?=(?:を|が|は|に|へ|で|から|まで|と|や|の))"
        ),
        reference_fragment_patterns=[],
        url_slug_surface_pattern="^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+$",
        long_phrase_particles=["を"],
        weak_context_surfaces=[],
        generic_context_surfaces=[],
        generic_context_tokens=[],
        part_of_parent_tokens=[],
        strong_signal_feature_tags=[],
        strong_signal_roles=[],
        short_hiragana_fragment_pattern="^[ぁ-ゖー]{1,2}$",
        inflection_tail_surfaces=["た"],
        predicate_tail_surfaces=["する"],
        predicate_tail_parts=["する"],
        function_word_parts=[],
    )
    candidates = ConceptCandidateExtractor(candidate_extraction_policy=policy).extract(
        analysis_fragments=[_fragment("vault を保護してください。")],
        existing_concepts=[],
    )

    assert all(candidate.surface != "vault" for candidate in candidates)
