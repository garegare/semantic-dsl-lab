from typing import Any, Literal

from pydantic import BaseModel, Field

ConceptRole = Literal[
    "actor",
    "object",
    "target",
    "source",
    "destination",
    "role_context",
    "event_source",
    "topic",
    "tool",
    "context",
    "result",
]


class ConceptCandidate(BaseModel):
    """既存 concept 辞書へ追加検討する候補。"""

    candidate_id: str
    surface: str
    normalization_cluster_id: str | None = None
    local_concept_id: str = ""
    suggested_concept_id: str
    suggested_type: str
    aliases: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    source_block_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    roles: list[ConceptRole] = Field(default_factory=list)
    heading_paths: list[list[str]] = Field(default_factory=list)
    occurrence_count: int = 0
    confidence: float = 0.0
    review_priority: int = 0
    parent_candidate_id: str | None = None
    suppressed_by_candidate_id: str | None = None
    candidate_relation: Literal[
        "part_of",
        "alias_of",
        "alias_candidate",
        "subspan_of",
        "granularity_of",
    ] | None = None
    warnings: list["CandidateWarning"] = Field(default_factory=list)
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class ConceptSeedEntry(BaseModel):
    """bootstrap 用 concept 候補 seed。"""

    canonical: str
    variants: list[str] = Field(default_factory=list)
    concept_id: str
    concept_type: str


class ResultCandidate(BaseModel):
    """既存 result 辞書へ追加検討する候補。"""

    candidate_id: str
    surface: str
    normalization_cluster_id: str | None = None
    suggested_result_id: str
    aliases: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    source_block_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    review_priority: int = 0
    warnings: list["CandidateWarning"] = Field(default_factory=list)
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class TemplateCandidate(BaseModel):
    """AST 化できなかった表現から起こす template 候補。"""

    candidate_id: str
    pattern_text: str
    suggested_template_id: str
    suggested_output_op: str
    required_slots: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    review_priority: int = 0
    warnings: list["CandidateWarning"] = Field(default_factory=list)
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class ProfileRuleCandidate(BaseModel):
    """document_profile へ追加検討する rule 候補。"""

    candidate_id: str
    pattern: str
    effect: str
    target_layer: str
    source_fragment_ids: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    review_priority: int = 0
    warnings: list["CandidateWarning"] = Field(default_factory=list)
    status: Literal["candidate", "approved", "rejected"] = "candidate"


class CandidateWarning(BaseModel):
    """候補の削除ではなく review 補助として扱う warning。"""

    warning_id: str
    candidate_id: str | None = None
    fragment_id: str
    warning_label: str
    message: str
    evidence: list[str] = Field(default_factory=list)
    severity: Literal["info", "warning", "needs_review"] = "warning"


class BootstrapReviewItem(BaseModel):
    """候補確認用の review item。"""

    review_id: str
    candidate_type: Literal["concept", "result", "template", "profile_rule"]
    candidate_id: str
    source_text: str
    suggestion: str
    evidence: list[str] = Field(default_factory=list)
    review_priority: int = 0
    warnings: list[CandidateWarning] = Field(default_factory=list)
    similarity_group_ids: list[str] = Field(default_factory=list)
    similarity_summary: str = ""
    related_candidate_ids: list[str] = Field(default_factory=list)
    review_status: Literal["pending", "approved", "edited", "rejected"] = "pending"
    reviewer_note: str = ""


class CandidateSimilarity(BaseModel):
    """候補間の機械判定による類似関係。"""

    similarity_id: str
    left_candidate_id: str
    right_candidate_id: str
    relation_type: Literal[
        "same_surface",
        "alias_candidate",
        "parent_child_candidate",
        "subspan_candidate",
        "granularity_candidate",
        "related_context_candidate",
        "needs_ai_review",
        "needs_human_review",
    ]
    score: float
    reasons: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = 0.0


class CandidateSimilarityGroup(BaseModel):
    """類似候補を review 用にまとめた確認グループ。"""

    group_id: str
    candidate_ids: list[str] = Field(default_factory=list)
    representative_candidate_id: str | None = None
    group_type: Literal[
        "merge_candidate",
        "alias_candidate",
        "parent_child_candidate",
        "related_candidate",
        "needs_review",
    ]
    score: float
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AICandidateInputCandidate(BaseModel):
    """AI候補整理へ渡す concept candidate の圧縮表現。"""

    candidate_id: str
    surface: str
    local_concept_id: str | None = None
    suggested_concept_id: str | None = None
    suggested_type: str | None = None
    aliases: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    confidence: float | None = None
    review_priority: int | None = None
    parent_candidate_id: str | None = None
    candidate_relation: str | None = None
    warnings: list[str] = Field(default_factory=list)
    evidence_texts: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    heading_paths: list[list[str]] = Field(default_factory=list)
    queue_type: Literal["merge", "split", "context", "manual"] | None = None
    queue_reason: str | None = None
    queue_notes: list[str] = Field(default_factory=list)


class AICandidateInputSimilarity(BaseModel):
    """AI候補整理へ渡す candidate similarity。"""

    left_candidate_id: str
    right_candidate_id: str
    relation_type: str
    score: float
    reasons: list[str] = Field(default_factory=list)


class AICandidateReviewConstraints(BaseModel):
    """AI候補整理時の固定制約。"""

    output_json_only: bool = True
    do_not_auto_approve: bool = True
    use_representative_concept_id: bool = True
    max_aliases: int = 10
    max_review_notes: int = 5


class AICandidateReviewInput(BaseModel):
    """LLM に渡す AI候補整理入力。"""

    input_id: str
    group_id: str | None = None
    task: str
    candidates: list[AICandidateInputCandidate] = Field(default_factory=list)
    similarities: list[AICandidateInputSimilarity] = Field(default_factory=list)
    context_hints: list[str] = Field(default_factory=list)
    queue_type: Literal[
        "merge",
        "split",
        "context",
        "manual",
        "suppressed",
        "product_conflict",
        "singleton",
    ] | None = None
    queue_reason: str | None = None
    queue_notes: list[str] = Field(default_factory=list)
    constraints: AICandidateReviewConstraints = Field(
        default_factory=AICandidateReviewConstraints
    )
    source_summary: str | None = None


class AICandidateManualReviewItem(BaseModel):
    """LLM へ渡さず人間確認へ回す AI候補整理対象。"""

    review_item_id: str
    group_id: str | None = None
    candidate_ids: list[str] = Field(default_factory=list)
    candidates: list[AICandidateInputCandidate] = Field(default_factory=list)
    similarities: list[AICandidateInputSimilarity] = Field(default_factory=list)
    context_hints: list[str] = Field(default_factory=list)
    queue_type: Literal[
        "context",
        "manual",
        "suppressed",
        "product_conflict",
        "singleton",
    ] = "manual"
    queue_reason: str | None = None
    queue_notes: list[str] = Field(default_factory=list)
    source_summary: str | None = None
    reason_code: str
    reason_message: str
    suggested_types: list[str] = Field(default_factory=list)
    relation_types: list[str] = Field(default_factory=list)
    max_review_priority: int | None = None


class AICandidateReviewSkippedItem(BaseModel):
    """LLM 対象外にした理由を残す監査ログ。"""

    skipped_item_id: str
    group_id: str | None = None
    candidate_ids: list[str] = Field(default_factory=list)
    candidate_surfaces: list[str] = Field(default_factory=list)
    queue_type: Literal[
        "merge",
        "split",
        "context",
        "manual",
        "suppressed",
        "product_conflict",
        "singleton",
    ] | None = None
    queue_reason: str | None = None
    queue_notes: list[str] = Field(default_factory=list)
    reason_code: str
    reason_message: str
    suggested_types: list[str] = Field(default_factory=list)
    relation_types: list[str] = Field(default_factory=list)
    similarity_count: int = 0
    max_review_priority: int | None = None
    context_hints: list[str] = Field(default_factory=list)


class AICandidateReviewBuildResult(BaseModel):
    """AI候補整理入力の振り分け結果。"""

    ai_review_inputs: list[AICandidateReviewInput] = Field(default_factory=list)
    ai_merge_review_inputs: list[AICandidateReviewInput] = Field(default_factory=list)
    ai_split_review_inputs: list[AICandidateReviewInput] = Field(default_factory=list)
    ai_context_review_items: list[AICandidateManualReviewItem] = Field(default_factory=list)
    ai_singleton_candidate_items: list[AICandidateManualReviewItem] = Field(
        default_factory=list
    )
    ai_suppressed_items: list[AICandidateManualReviewItem] = Field(default_factory=list)
    ai_product_conflict_items: list[AICandidateManualReviewItem] = Field(
        default_factory=list
    )
    ai_manual_review_items: list[AICandidateManualReviewItem] = Field(default_factory=list)
    ai_review_input_skipped: list[AICandidateReviewSkippedItem] = Field(
        default_factory=list
    )
    ai_review_queue_summary: dict[str, Any] = Field(default_factory=dict)


class AICandidateSuggestion(BaseModel):
    """LLM が返す AI整理案。"""

    suggestion_id: str
    suggestion_type: Literal[
        "concept_group",
        "concept_alias",
        "concept_split",
        "concept_reject",
        "needs_human_review",
    ]
    representative_concept_id: str
    canonical_name: str
    type: str
    aliases: list[str] = Field(default_factory=list)
    source_candidate_ids: list[str]
    merge_candidate_ids: list[str] = Field(default_factory=list)
    merge_candidates: list[str] = Field(default_factory=list)
    separate_candidate_ids: list[str] = Field(default_factory=list)
    separate_candidates: list[str] = Field(default_factory=list)
    raw_review_notes: list[str] = Field(default_factory=list)
    review_notes: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float
    status: Literal[
        "needs_review",
        "approved",
        "edited",
        "rejected",
        "invalid",
    ] = "needs_review"


class AICandidateSuggestionBatch(BaseModel):
    """複数 suggestion をまとめた AI整理案バッチ。"""

    batch_id: str
    input_id: str
    group_id: str | None = None
    suggestions: list[AICandidateSuggestion] = Field(default_factory=list)
    invalid_items: list[dict[str, Any]] = Field(default_factory=list)
    status: Literal["valid", "partial", "invalid"] = "valid"


class AICandidateLLMRawResponse(BaseModel):
    """LLM backend から取得した raw response。"""

    backend: str
    model: str | None = None
    input_id: str
    group_id: str | None = None
    prompt_hash: str
    raw_text: str
    raw_json: dict[str, Any] | list[Any] | None = None
    created_at: str
    attempt: int = 1
    retry_triggered_by: str | None = None
    status: Literal["ok", "error"] = "ok"
    error_message: str | None = None


class AICandidateLLMRunArtifacts(BaseModel):
    """LLM 実行の中間成果物。"""

    raw_responses: list[AICandidateLLMRawResponse] = Field(default_factory=list)
    repaired_payloads: list[dict[str, Any]] = Field(default_factory=list)
    validated_batches: list[AICandidateSuggestionBatch] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


AiCandidateCurationInput = AICandidateReviewInput


class ResourceBootstrapResult(BaseModel):
    """bootstrap pipeline の返却 DTO。"""

    concept_candidates: list[ConceptCandidate] = Field(default_factory=list)
    result_candidates: list[ResultCandidate] = Field(default_factory=list)
    template_candidates: list[TemplateCandidate] = Field(default_factory=list)
    profile_rule_candidates: list[ProfileRuleCandidate] = Field(default_factory=list)
    candidate_similarities: list[CandidateSimilarity] = Field(default_factory=list)
    candidate_similarity_groups: list[CandidateSimilarityGroup] = Field(default_factory=list)
    ai_candidate_review_inputs: list[AICandidateReviewInput] = Field(default_factory=list)
    ai_manual_review_items: list[AICandidateManualReviewItem] = Field(default_factory=list)
    ai_review_input_skipped: list[AICandidateReviewSkippedItem] = Field(default_factory=list)
    review_items: list[BootstrapReviewItem] = Field(default_factory=list)

    @property
    def ai_candidate_curation_inputs(self) -> list[AICandidateReviewInput]:
        return self.ai_candidate_review_inputs


class ApplyResult(BaseModel):
    """approved candidate の正本反映結果。"""

    applied_concepts: list[str] = Field(default_factory=list)
    applied_results: list[str] = Field(default_factory=list)
    applied_templates: list[str] = Field(default_factory=list)
    applied_profile_rules: list[str] = Field(default_factory=list)
    applied_profile_term_settings: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    dry_run: bool = True


class CompiledDraftResources(BaseModel):
    """temporary resource として出力した merged JSON への参照。"""

    concepts_path: str
    results_path: str
    templates_path: str
    document_profile_path: str
    notes: list[str] = Field(default_factory=list)


class DraftEvaluationResult(BaseModel):
    """draft resource 適用前後の抽出結果比較。"""

    before_rules: int
    after_rules: int
    before_fallback_queue: int
    after_fallback_queue: int
    before_review_queue: int
    after_review_queue: int
    notes: list[str] = Field(default_factory=list)
