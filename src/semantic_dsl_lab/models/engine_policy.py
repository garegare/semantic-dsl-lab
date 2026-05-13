from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HeuristicRuleSet(BaseModel):
    particles: list[str] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)
    stopwords: list[str] = Field(default_factory=list)
    discourse_markers: list[str] = Field(default_factory=list)
    reference_markers: list[str] = Field(default_factory=list)
    reference_pronouns: list[str] = Field(default_factory=list)
    obligation_signals: list[str] = Field(default_factory=list)
    sentence_end_function_words: list[str] = Field(default_factory=list)
    condition_cues: list[str] = Field(default_factory=list)
    sahen_noun_hints: list[str] = Field(default_factory=list)
    su_godan_stem_hints: list[str] = Field(default_factory=list)
    predicate_suffixes: list[str] = Field(default_factory=list)
    tool_predicates: list[str] = Field(default_factory=list)
    result_cues: list[str] = Field(default_factory=list)


class RolePatternRule(BaseModel):
    particle: str
    role: str
    confidence: float
    evidence: str
    next_predicates: list[str] = Field(default_factory=list)


class ClauseSplitBoundarySpec(BaseModel):
    rule_id: str
    effect: str
    suppression_effect: str
    pattern: str
    priority: int
    confidence: float
    boundary_mode: Literal["start", "end"] = "end"


class ClauseSplitRuleSet(BaseModel):
    fragmentable_block_types: list[str] = Field(default_factory=list)
    supported_fragment_effects: list[str] = Field(default_factory=list)
    condition_tail_pattern: str
    state_tail_pattern: str
    exception_tail_pattern: str
    exclusion_tail_pattern: str
    unit_start_pattern: str
    condition_head_pattern: str
    boundary_specs: list[ClauseSplitBoundarySpec] = Field(default_factory=list)


class SimilarityScoreWeights(BaseModel):
    same_cluster: float
    same_normalized_surface: float
    same_canonical_surface: float
    alias_overlap: float
    containment: float
    token_overlap_high: float
    token_overlap_medium: float
    same_roles: float
    same_suggested_type: float
    same_heading_path: float
    same_fragment: float
    same_source_block: float
    type_conflict_penalty: float
    type_mismatch_penalty: float
    reference_warning_penalty: float
    generic_surface_penalty: float


class SimilarityRelationThresholds(BaseModel):
    graph_link_min: float
    token_overlap_high: float
    token_overlap_medium: float
    type_mismatch_review: float
    type_conflict_review: float
    needs_ai_review: float
    same_heading_context: float
    related_context: float


class SimilarityPolicy(BaseModel):
    generic_context_surfaces: list[str] = Field(default_factory=list)
    short_generic_surfaces: list[str] = Field(default_factory=list)
    role_conflict_types: list[list[str]] = Field(default_factory=list)
    action_alias_suffixes: list[str] = Field(default_factory=list)
    partial_relation_types: list[str] = Field(default_factory=list)
    score_weights: SimilarityScoreWeights
    relation_thresholds: SimilarityRelationThresholds


class CandidateExtractionStopwords(BaseModel):
    english: list[str] = Field(default_factory=list)
    japanese: list[str] = Field(default_factory=list)


class CandidateExtractionPolicy(BaseModel):
    stopwords: CandidateExtractionStopwords
    generic_function_surfaces: list[str] = Field(default_factory=list)
    discourse_marker_surfaces: list[str] = Field(default_factory=list)
    reference_pronoun_surfaces: list[str] = Field(default_factory=list)
    low_value_context_surfaces: list[str] = Field(default_factory=list)
    conditional_cues: list[str] = Field(default_factory=list)
    action_suffixes: list[str] = Field(default_factory=list)
    action_pattern: str
    entity_context_pattern: str
    reference_fragment_patterns: list[str] = Field(default_factory=list)
    url_slug_surface_pattern: str
    long_phrase_particles: list[str] = Field(default_factory=list)
    weak_context_surfaces: list[str] = Field(default_factory=list)
    generic_context_surfaces: list[str] = Field(default_factory=list)
    generic_context_tokens: list[str] = Field(default_factory=list)
    part_of_parent_tokens: list[str] = Field(default_factory=list)
    strong_signal_feature_tags: list[str] = Field(default_factory=list)
    strong_signal_roles: list[str] = Field(default_factory=list)
    short_hiragana_fragment_pattern: str
    inflection_tail_surfaces: list[str] = Field(default_factory=list)
    predicate_tail_surfaces: list[str] = Field(default_factory=list)
    predicate_tail_parts: list[str] = Field(default_factory=list)
    function_word_parts: list[str] = Field(default_factory=list)


class SpecKnowledgePolicy(BaseModel):
    glossary_patterns: list[str] = Field(default_factory=list)
    rationale_keywords: list[str] = Field(default_factory=list)
    unresolved_keywords: list[str] = Field(default_factory=list)
    assumption_keywords: list[str] = Field(default_factory=list)
    constraint_keywords: list[str] = Field(default_factory=list)
    example_keywords: list[str] = Field(default_factory=list)
    note_keywords: list[str] = Field(default_factory=list)
    glossary_subject_candidate_enabled: bool = True
    glossary_subject_partial_match_min_confidence: float = 0.75
    default_classified_confidence: float = 0.7
    default_unknown_confidence: float = 0.4
    rationale_link_confidence: float = 0.7
    rationale_link_requires_adjacent_rule: bool = True
    rationale_diagnostics_enabled: bool = False
    rationale_diagnostics_scope: Literal["rule", "target_group", "section_group"] = "rule"
    rationale_required_for_obligations: list[str] = Field(default_factory=list)
    rationale_required_for_concepts: list[str] = Field(default_factory=list)
    rationale_required_for_security_sensitive_targets: bool = False


class AstQualitySuppression(BaseModel):
    finding_type: str
    target_concept_id: str | None = None
    reason: str = ""


class AstQualityPolicy(BaseModel):
    suppressions: list[AstQualitySuppression] = Field(default_factory=list)
