import json

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateLLMRawResponse,
    AICandidateReviewInput,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_repair_service import (
    AICandidateSuggestionRepairService,
)
from semantic_dsl_lab.services.ai_candidate_suggestion_validator import (
    AICandidateSuggestionValidator,
)


def _repair_service() -> AICandidateSuggestionRepairService:
    return AICandidateSuggestionRepairService(
        contextual_merge_blocklist=["コード", "使用", "スクリプト"]
    )


def _review_input() -> AICandidateReviewInput:
    return AICandidateReviewInput(
        input_id="AIRI-001",
        group_id="CSG-001",
        task="task",
        candidates=[
            AICandidateInputCandidate(
                candidate_id="CC-001",
                surface="personal access token",
                suggested_concept_id="C_PERSONAL_ACCESS_TOKEN",
                suggested_type="entity",
                review_priority=10,
            ),
            AICandidateInputCandidate(
                candidate_id="CC-002",
                surface="access token",
                suggested_concept_id="C_ACCESS_TOKEN",
                suggested_type="entity",
                review_priority=7,
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-003",
                surface="token",
                suggested_concept_id="C_TOKEN_GENERIC",
                suggested_type="entity",
                review_priority=2,
                warnings=["weak_context_word"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-004",
                surface="GITHUB_TOKEN",
                suggested_concept_id="C_GITHUB_TOKEN",
                suggested_type="entity",
                review_priority=9,
            ),
            AICandidateInputCandidate(
                candidate_id="CC-005",
                surface="REST API",
                suggested_concept_id="C_REST_API",
                suggested_type="entity",
                review_priority=8,
            ),
            AICandidateInputCandidate(
                candidate_id="CC-006",
                surface="REST",
                suggested_concept_id="C_REST",
                suggested_type="entity",
                review_priority=4,
                candidate_relation="subspan_of",
                warnings=["subspan_candidate"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-007",
                surface="格納し",
                suggested_concept_id="C_STORE_ACTION",
                suggested_type="entity",
                review_priority=1,
            ),
            AICandidateInputCandidate(
                candidate_id="CC-008",
                surface="認証資格情報",
                suggested_concept_id="C_CREDENTIAL",
                suggested_type="entity",
                review_priority=9,
            ),
            AICandidateInputCandidate(
                candidate_id="CC-009",
                surface="暗号化されていない認証資格情報",
                suggested_concept_id="C_PLAINTEXT_CREDENTIAL",
                suggested_type="entity",
                review_priority=5,
                candidate_relation="granularity_of",
                warnings=["granularity_candidate"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-010",
                surface="コード",
                suggested_concept_id="C_CODE",
                suggested_type="entity",
                review_priority=3,
                roles=["context"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-011",
                surface="使用",
                suggested_concept_id="C_USAGE",
                suggested_type="entity",
                review_priority=3,
                roles=["context"],
            ),
            AICandidateInputCandidate(
                candidate_id="CC-012",
                surface="スクリプト",
                suggested_concept_id="C_SCRIPT",
                suggested_type="entity",
                review_priority=3,
                roles=["context"],
            ),
        ],
    )


def _raw_response(raw_text: str) -> AICandidateLLMRawResponse:
    return AICandidateLLMRawResponse(
        backend="mock",
        model="mock-fixed",
        input_id="AIRI-001",
        group_id="CSG-001",
        prompt_hash="hash",
        raw_text=raw_text,
        created_at="2026-04-29T00:00:00+00:00",
        status="ok",
    )


def test_repair_wraps_single_object_and_normalizes_fields() -> None:
    payload = {
        "representative_concept_id": "C_CREDENTIAL",
        "canonical_name": "認証資格情報",
        "type": "concept_split",
        "source_candidate_ids": ["CC-008"],
        "merge_candidates": ["CC-008", "credential alias"],
        "separate_candidates": ["CC-009"],
        "review_notes": "note",
        "evidence": {"surface": "認証資格情報", "reason": "contained"},
        "confidence": 0.8,
        "status": "approved",
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert repaired["batch_id"] == "AISB-AIRI-001"
    assert repaired["input_id"] == "AIRI-001"
    assert suggestion["suggestion_id"] == "AIRI-001-S001"
    assert suggestion["suggestion_type"] == "concept_split"
    assert suggestion["type"] == "entity"
    assert suggestion["raw_review_notes"] == []
    assert suggestion["review_notes"][0] == "代表候補は 認証資格情報 です。"
    assert suggestion["evidence"] == ["surface: 認証資格情報", "reason: contained"]
    assert suggestion["status"] == "needs_review"
    assert suggestion["merge_candidate_ids"] == []
    assert suggestion["merge_candidates"] == []
    assert suggestion["separate_candidate_ids"] == ["CC-009"]
    assert suggestion["separate_candidates"] == ["暗号化されていない認証資格情報"]


def test_repair_compiles_llm_decisions_into_full_suggestion_shape() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_split",
                "representative_candidate_id": "CC-008",
                "merge_candidate_ids": [],
                "separate_candidate_ids": ["CC-009"],
                "review_notes": "粒度差があるため分ける",
                "confidence": 0.7,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["representative_concept_id"] == "C_CREDENTIAL"
    assert suggestion["canonical_name"] == "認証資格情報"
    assert suggestion["type"] == "entity"
    assert suggestion["source_candidate_ids"] == ["CC-008", "CC-009"]
    assert suggestion["separate_candidates"] == ["暗号化されていない認証資格情報"]
    assert suggestion["status"] == "needs_review"
    assert suggestion["suggestion_type"] == "concept_split"
    assert any("subspan/granularity 候補" in note for note in suggestion["review_notes"])


def test_repair_concept_alias_with_separate_becomes_split() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_alias",
                "representative_candidate_id": "CC-001",
                "merge_candidate_ids": ["CC-004"],
                "separate_candidate_ids": ["CC-002"],
                "review_notes": ["initial"],
                "confidence": 0.8,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert any(
        "concept_alias ではなく concept_split" in note
        for note in suggestion["review_notes"]
    )


def test_repair_concept_group_with_separate_becomes_split() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-001",
                "merge_candidate_ids": ["CC-004"],
                "separate_candidate_ids": ["CC-002"],
                "review_notes": ["initial"],
                "confidence": 0.8,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert any(
        "concept_group ではなく concept_split" in note
        for note in suggestion["review_notes"]
    )


def test_repair_empty_merge_with_separate_only_becomes_split() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_alias",
                "representative_candidate_id": "CC-008",
                "merge_candidate_ids": [],
                "separate_candidate_ids": ["CC-009"],
                "review_notes": ["initial"],
                "confidence": 0.7,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert any("暗号化されていない認証資格情報" in note for note in suggestion["review_notes"])


def test_repair_moves_risky_merge_to_separate_and_keeps_safe_merge() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-005",
                "merge_candidate_ids": ["CC-006", "CC-004"],
                "separate_candidate_ids": [],
                "review_notes": ["統合候補"],
                "confidence": 0.9,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert suggestion["merge_candidate_ids"] == ["CC-004"]
    assert suggestion["separate_candidate_ids"] == ["CC-006"]
    assert suggestion["raw_review_notes"] == ["統合候補"]
    assert any("REST は subspan/granularity 候補" in note for note in suggestion["review_notes"])


def test_repair_moves_contextual_merge_candidate_to_separate() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-008",
                "merge_candidate_ids": ["CC-010"],
                "separate_candidate_ids": [],
                "review_notes": ["コードは文脈として関連するが、別の概念となる可能性がある。"],
                "confidence": 0.75,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert suggestion["merge_candidate_ids"] == []
    assert suggestion["separate_candidate_ids"] == ["CC-010"]
    assert any("文脈語または利用文脈候補" in note for note in suggestion["review_notes"])


def test_repair_moves_all_risky_merge_to_separate_without_forcing_human_review() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-001",
                "merge_candidate_ids": ["CC-002", "CC-003"],
                "separate_candidate_ids": [],
                "review_notes": ["initial"],
                "confidence": 0.8,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert suggestion["merge_candidate_ids"] == []
    assert sorted(suggestion["separate_candidate_ids"]) == ["CC-002", "CC-003"]


def test_repair_rewrites_risky_representative_to_safer_candidate() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_split",
                "representative_candidate_id": "CC-003",
                "merge_candidate_ids": [],
                "separate_candidate_ids": ["CC-001"],
                "review_notes": ["initial"],
                "confidence": 0.8,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["representative_candidate_id"] == "CC-001"
    assert suggestion["representative_concept_id"] == "C_PERSONAL_ACCESS_TOKEN"
    assert suggestion["canonical_name"] == "personal access token"
    assert suggestion["type"] == "entity"
    assert any("safer candidate に補正" in note for note in suggestion["review_notes"])


def test_repair_removes_rewritten_representative_from_merge_refs() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-003",
                "merge_candidate_ids": ["CC-001"],
                "separate_candidate_ids": [],
                "review_notes": ["initial"],
                "confidence": 0.8,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["representative_candidate_id"] == "CC-001"
    assert suggestion["merge_candidate_ids"] == []


def test_repair_adds_note_consistency_warning_for_representative_mismatch() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_split",
                "representative_candidate_id": "CC-008",
                "merge_candidate_ids": [],
                "separate_candidate_ids": ["CC-009"],
                "review_notes": ["CC-009 を代表とする"],
                "confidence": 0.6,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["raw_review_notes"] == ["CC-009 を代表とする"]
    assert any("raw_review_notes に退避" in note for note in suggestion["review_notes"])


def test_repair_adds_warning_when_needs_human_review_keeps_merge_like_note() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-010",
                "merge_candidate_ids": ["CC-011", "CC-012"],
                "separate_candidate_ids": [],
                "review_notes": ["代表概念として統合する。"],
                "confidence": 0.7,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "needs_human_review"
    assert suggestion["raw_review_notes"] == ["代表概念として統合する。"]
    assert any("人間確認が必要" in note for note in suggestion["review_notes"])


def test_repair_rewrites_verb_like_entity_alias_to_split() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_alias",
                "representative_candidate_id": "CC-008",
                "merge_candidate_ids": ["CC-007"],
                "separate_candidate_ids": [],
                "review_notes": ["initial"],
                "confidence": 0.75,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["suggestion_type"] == "concept_split"
    assert suggestion["merge_candidate_ids"] == []
    assert suggestion["separate_candidate_ids"] == ["CC-007"]
    assert any("動詞活用形に見える候補" in note for note in suggestion["review_notes"])


def test_repair_preserves_raw_review_notes_and_rewrites_display_notes_for_airi_007() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-001",
                "merge_candidate_ids": ["CC-002", "CC-003", "CC-004"],
                "separate_candidate_ids": [],
                "review_notes": ["access token と token を含める"],
                "confidence": 0.8,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["merge_candidate_ids"] == ["CC-004"]
    assert sorted(suggestion["separate_candidate_ids"]) == ["CC-002", "CC-003"]
    assert suggestion["raw_review_notes"] == ["access token と token を含める"]
    assert any(
        "access token は subspan/granularity 候補" in note
        for note in suggestion["review_notes"]
    )
    assert any("token は 文脈語または利用文脈候補" in note for note in suggestion["review_notes"])
    assert "_semantic_guard_flags" in suggestion
    assert "note_rewrites" in suggestion["_semantic_guard_flags"]
    assert "raw_notes_preserved" in suggestion["_semantic_guard_flags"]


def test_repair_generates_machine_notes_for_separate_only_case() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_split",
                "representative_candidate_id": "CC-008",
                "merge_candidate_ids": [],
                "separate_candidate_ids": ["CC-009"],
                "review_notes": [],
                "confidence": 0.7,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )

    suggestion = repaired["suggestions"][0]
    assert suggestion["raw_review_notes"] == []
    assert suggestion["review_notes"] == [
        "代表候補は 認証資格情報 です。",
        (
            "暗号化されていない認証資格情報 は subspan/granularity 候補のため、"
            "merge ではなく separate として扱います。"
        ),
    ]


def test_repair_preserves_unknown_source_candidate_ids_for_validator() -> None:
    payload = {
        "suggestions": [
            {
                "suggestion_id": "S-001",
                "suggestion_type": "concept_group",
                "representative_concept_id": "C_TOKEN",
                "canonical_name": "token",
                "type": "entity",
                "source_candidate_ids": ["CC-999"],
                "confidence": 0.9,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )
    validated = AICandidateSuggestionValidator().validate_payload(
        repaired,
        review_inputs=[_review_input()],
    )

    assert validated[0].status == "invalid"
    assert validated[0].invalid_items[0]["kind"] == "unknown_source_candidate_ids"


def test_repair_keeps_safe_group_valid_for_validator() -> None:
    payload = {
        "decisions": [
            {
                "suggestion_type": "concept_group",
                "representative_candidate_id": "CC-001",
                "merge_candidate_ids": ["CC-004"],
                "separate_candidate_ids": [],
                "review_notes": ["safe merge"],
                "confidence": 0.9,
            }
        ]
    }

    repaired = _repair_service().repair(
        _raw_response(json.dumps(payload, ensure_ascii=False)),
        review_input=_review_input(),
    )
    validated = AICandidateSuggestionValidator().validate_payload(
        repaired,
        review_inputs=[_review_input()],
    )

    assert repaired["suggestions"][0]["suggestion_type"] == "concept_group"
    assert validated[0].status == "valid"


def test_repair_unparsed_raw_text_becomes_invalid_batch() -> None:
    repaired = _repair_service().repair(
        _raw_response("not json at all"),
        review_input=_review_input(),
    )
    validated = AICandidateSuggestionValidator().validate_payload(
        repaired,
        review_inputs=[_review_input()],
    )

    assert validated[0].status == "partial"
    assert any(
        item.get("reason_code") == "empty_suggestions"
        for item in validated[0].invalid_items
    )
