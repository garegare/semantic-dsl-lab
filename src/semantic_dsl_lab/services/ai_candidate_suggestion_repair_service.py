import json
from collections.abc import Mapping
from typing import Any

from semantic_dsl_lab.models.bootstrap import (
    AICandidateInputCandidate,
    AICandidateLLMRawResponse,
    AICandidateReviewInput,
)


class AICandidateSuggestionRepairService:
    """LLM raw response を validator に渡しやすい shape へ寄せる。"""

    _SUGGESTION_TYPES = {
        "concept_group",
        "concept_alias",
        "concept_split",
        "concept_reject",
        "needs_human_review",
    }
    _RISKY_WARNING_LABELS = {
        "reference_derived_candidate",
        "subspan_candidate",
        "granularity_candidate",
        "weak_context_word",
        "generic_surface_role",
    }

    def repair(
        self,
        raw_response: AICandidateLLMRawResponse,
        *,
        review_input: AICandidateReviewInput,
    ) -> dict[str, Any]:
        if raw_response.status == "error":
            return {
                "batch_id": f"AISB-{review_input.input_id}",
                "input_id": review_input.input_id,
                "group_id": review_input.group_id,
                "suggestions": {
                    "backend_error": raw_response.error_message or "backend_error",
                },
            }

        payload = self._parse_payload(raw_response.raw_text)
        if payload is None:
            return {
                "batch_id": f"AISB-{review_input.input_id}",
                "input_id": review_input.input_id,
                "group_id": review_input.group_id,
                "suggestions": {
                    "unparsed_raw_text": raw_response.raw_text,
                },
            }
        return self._repair_batch_payload(payload, review_input=review_input)

    def _parse_payload(self, raw_text: str) -> Any | None:
        stripped = raw_text.strip()
        if not stripped:
            return None
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass

        for open_char, close_char in (("{", "}"), ("[", "]")):
            start = stripped.find(open_char)
            end = stripped.rfind(close_char)
            if start == -1 or end == -1 or end <= start:
                continue
            candidate = stripped[start : end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue
        return None

    def _repair_batch_payload(
        self,
        payload: Any,
        *,
        review_input: AICandidateReviewInput,
    ) -> dict[str, Any]:
        candidate_by_id = {
            candidate.candidate_id: candidate for candidate in review_input.candidates
        }
        normalized = self._coerce_to_batch_like(payload, review_input=review_input)
        suggestions_payload = normalized.get("suggestions", [])
        if not isinstance(suggestions_payload, list):
            return {
                "batch_id": str(normalized.get("batch_id") or f"AISB-{review_input.input_id}"),
                "input_id": review_input.input_id,
                "group_id": review_input.group_id,
                "suggestions": suggestions_payload,
            }

        batch: dict[str, Any] = {
            "batch_id": str(normalized.get("batch_id") or f"AISB-{review_input.input_id}"),
            "input_id": review_input.input_id,
            "group_id": review_input.group_id,
            "suggestions": [],
        }
        for index, suggestion_payload in enumerate(suggestions_payload, start=1):
            if not isinstance(suggestion_payload, dict):
                batch["suggestions"].append(suggestion_payload)
                continue
            batch["suggestions"].append(
                self._repair_suggestion_payload(
                    suggestion_payload,
                    suggestion_index=index,
                    input_id=review_input.input_id,
                    candidate_by_id=candidate_by_id,
                )
            )
        return batch

    def _coerce_to_batch_like(
        self,
        payload: Any,
        *,
        review_input: AICandidateReviewInput,
    ) -> dict[str, Any]:
        if isinstance(payload, list):
            if not payload:
                return {"suggestions": []}
            if all(
                isinstance(item, dict) and "representative_candidate_id" in item
                for item in payload
            ):
                return {
                    "suggestions": [
                        self._compile_decision_to_suggestion(item, review_input=review_input)
                        for item in payload
                    ]
                }
            if all(isinstance(item, dict) and "suggestion_id" in item for item in payload):
                return {"suggestions": payload}
            if len(payload) == 1 and isinstance(payload[0], dict):
                return self._coerce_to_batch_like(payload[0], review_input=review_input)
            return {"suggestions": payload}
        if isinstance(payload, dict):
            if "decisions" in payload and isinstance(payload["decisions"], list):
                return {
                    "batch_id": payload.get("batch_id"),
                    "suggestions": [
                        self._compile_decision_to_suggestion(item, review_input=review_input)
                        if isinstance(item, dict)
                        else item
                        for item in payload["decisions"]
                    ],
                }
            if "suggestions" in payload:
                return payload
            if "representative_candidate_id" in payload:
                return {
                    "suggestions": [
                        self._compile_decision_to_suggestion(payload, review_input=review_input)
                    ]
                }
            if "suggestion_id" in payload or "canonical_name" in payload:
                return {"suggestions": [payload]}
            return payload
        return {"suggestions": payload}

    def _compile_decision_to_suggestion(
        self,
        decision_payload: dict[str, Any],
        *,
        review_input: AICandidateReviewInput,
    ) -> dict[str, Any]:
        representative_candidate_id = decision_payload.get("representative_candidate_id")
        representative_candidate = None
        if isinstance(representative_candidate_id, str):
            representative_candidate = next(
                (
                    candidate
                    for candidate in review_input.candidates
                    if candidate.candidate_id == representative_candidate_id
                ),
                None,
            )

        merge_ids = self._normalize_candidate_id_list(decision_payload.get("merge_candidate_ids"))
        separate_ids = self._normalize_candidate_id_list(
            decision_payload.get("separate_candidate_ids")
        )
        source_candidate_ids = self._dedupe(
            [
                candidate_id
                for candidate_id in [representative_candidate_id, *merge_ids, *separate_ids]
                if isinstance(candidate_id, str) and candidate_id.strip()
            ]
        )
        suggestion_type = decision_payload.get("suggestion_type")
        if not isinstance(suggestion_type, str) or suggestion_type not in self._SUGGESTION_TYPES:
            suggestion_type = "needs_human_review"

        return {
            "suggestion_type": suggestion_type,
            "representative_concept_id": (
                representative_candidate.suggested_concept_id
                if representative_candidate and representative_candidate.suggested_concept_id
                else decision_payload.get("representative_concept_id")
            ),
            "canonical_name": (
                representative_candidate.surface
                if representative_candidate is not None
                else decision_payload.get("canonical_name")
            ),
            "type": (
                representative_candidate.suggested_type
                if representative_candidate and representative_candidate.suggested_type
                else decision_payload.get("type")
            ),
            "aliases": self._normalize_text_list(decision_payload.get("aliases")),
            "source_candidate_ids": source_candidate_ids,
            "merge_candidate_ids": merge_ids,
            "merge_candidates": [],
            "separate_candidate_ids": separate_ids,
            "separate_candidates": [],
            "review_notes": self._normalize_text_list(decision_payload.get("review_notes")),
            "evidence": self._normalize_evidence(decision_payload.get("evidence")),
            "confidence": decision_payload.get("confidence", 0.0),
            "status": self._normalize_status(decision_payload.get("status")),
        }

    def _repair_suggestion_payload(
        self,
        suggestion_payload: dict[str, Any],
        *,
        suggestion_index: int,
        input_id: str,
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> dict[str, Any]:
        repaired = dict(suggestion_payload)
        raw_type = repaired.get("type")
        raw_suggestion_type = repaired.get("suggestion_type")
        if not raw_suggestion_type and raw_type in self._SUGGESTION_TYPES:
            repaired["suggestion_type"] = raw_type
        if repaired.get("suggestion_type") in self._SUGGESTION_TYPES and (
            raw_type is None or raw_type in self._SUGGESTION_TYPES
        ):
            repaired["type"] = self._infer_candidate_type(repaired, candidate_by_id)

        if "review_notes" in repaired:
            repaired["review_notes"] = self._normalize_text_list(repaired["review_notes"])
        if "evidence" in repaired:
            repaired["evidence"] = self._normalize_evidence(repaired["evidence"])

        repaired["status"] = self._normalize_status(repaired.get("status"))
        repaired["suggestion_id"] = str(
            repaired.get("suggestion_id") or f"{input_id}-S{suggestion_index:03d}"
        )

        merge_ids, merge_surfaces = self._normalize_candidate_refs(
            repaired.get("merge_candidate_ids"),
            repaired.get("merge_candidates"),
            candidate_by_id,
        )
        separate_ids, separate_surfaces = self._normalize_candidate_refs(
            repaired.get("separate_candidate_ids"),
            repaired.get("separate_candidates"),
            candidate_by_id,
        )
        repaired["merge_candidate_ids"] = merge_ids
        repaired["merge_candidates"] = merge_surfaces
        repaired["separate_candidate_ids"] = separate_ids
        repaired["separate_candidates"] = separate_surfaces
        return self._apply_merge_safety_guard(repaired, candidate_by_id)

    def _infer_candidate_type(
        self,
        suggestion_payload: Mapping[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> str:
        source_ids = suggestion_payload.get("source_candidate_ids")
        if isinstance(source_ids, list):
            for candidate_id in source_ids:
                candidate = candidate_by_id.get(candidate_id)
                if candidate is not None and candidate.suggested_type:
                    return candidate.suggested_type
        representative_concept_id = suggestion_payload.get("representative_concept_id")
        if isinstance(representative_concept_id, str):
            for candidate in candidate_by_id.values():
                if (
                    candidate.suggested_concept_id == representative_concept_id
                    and candidate.suggested_type
                ):
                    return candidate.suggested_type
        for candidate in candidate_by_id.values():
            if candidate.suggested_type:
                return candidate.suggested_type
        return "entity"

    def _normalize_text_list(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [str(item) for item in value if str(item).strip()]
        return [str(value)]

    def _normalize_evidence(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, Mapping):
            return [f"{key}: {self._stringify(value_item)}" for key, value_item in value.items()]
        if isinstance(value, list):
            normalized: list[str] = []
            for item in value:
                if isinstance(item, Mapping):
                    normalized.extend(
                        f"{key}: {self._stringify(value_item)}" for key, value_item in item.items()
                    )
                else:
                    normalized.append(str(item))
            return normalized
        return [str(value)]

    def _normalize_status(self, value: Any) -> str:
        if value == "approved":
            return "needs_review"
        if value in {"needs_review", "edited", "rejected", "invalid"}:
            return str(value)
        return "needs_review"

    def _normalize_candidate_id_list(self, value: Any) -> list[str]:
        if isinstance(value, str):
            return [value]
        if not isinstance(value, list):
            return []
        return [str(item) for item in value if str(item).strip()]

    def _apply_merge_safety_guard(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> dict[str, Any]:
        suggestion_type = suggestion_payload.get("suggestion_type")
        if suggestion_type not in {"concept_group", "concept_alias"}:
            return suggestion_payload

        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )

        if suggestion_type == "concept_group" and separate_candidate_ids:
            suggestion_payload["suggestion_type"] = "concept_split"
            self._append_review_note(
                suggestion_payload,
                "分離候補を含むため concept_group ではなく concept_split として扱う。",
            )

        risky_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if self._is_risky_merge_candidate(candidate_by_id.get(candidate_id))
        ]
        if not risky_merge_ids:
            return suggestion_payload

        safe_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if candidate_id not in set(risky_merge_ids)
        ]
        updated_separate_ids = self._dedupe(separate_candidate_ids + risky_merge_ids)
        suggestion_payload["merge_candidate_ids"] = safe_merge_ids
        suggestion_payload["merge_candidates"] = [
            candidate_by_id[candidate_id].surface
            for candidate_id in safe_merge_ids
            if candidate_id in candidate_by_id
        ]
        suggestion_payload["separate_candidate_ids"] = updated_separate_ids
        suggestion_payload["separate_candidates"] = [
            candidate_by_id[candidate_id].surface
            for candidate_id in updated_separate_ids
            if candidate_id in candidate_by_id
        ]
        suggestion_payload["suggestion_type"] = "needs_human_review"
        self._append_review_note(
            suggestion_payload,
            (
                "generic/subspan/granularity 系の候補が merge に含まれるため、"
                "自動統合を抑止して人間確認へ回す。"
            ),
        )
        return suggestion_payload

    def _is_risky_merge_candidate(
        self,
        candidate: AICandidateInputCandidate | None,
    ) -> bool:
        if candidate is None:
            return False
        if candidate.candidate_relation in {"subspan_of", "granularity_of"}:
            return True
        if any(warning in self._RISKY_WARNING_LABELS for warning in candidate.warnings):
            return True
        return False

    def _append_review_note(
        self,
        suggestion_payload: dict[str, Any],
        note: str,
    ) -> None:
        review_notes = self._normalize_text_list(suggestion_payload.get("review_notes"))
        if note not in review_notes:
            review_notes.append(note)
        suggestion_payload["review_notes"] = review_notes

    def _normalize_candidate_refs(
        self,
        candidate_ids_value: Any,
        candidates_value: Any,
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> tuple[list[str], list[str]]:
        candidate_ids: list[str] = []
        surfaces: list[str] = []

        if isinstance(candidate_ids_value, list):
            for item in candidate_ids_value:
                if isinstance(item, str):
                    candidate_ids.append(item)
        if isinstance(candidates_value, list):
            for item in candidates_value:
                if isinstance(item, str) and item in candidate_by_id:
                    candidate_ids.append(item)
                    surfaces.append(candidate_by_id[item].surface)
                else:
                    surfaces.append(str(item))
        elif candidates_value is not None:
            if isinstance(candidates_value, str) and candidates_value in candidate_by_id:
                candidate_ids.append(candidates_value)
                surfaces.append(candidate_by_id[candidates_value].surface)
            else:
                surfaces.append(str(candidates_value))

        deduped_ids = self._dedupe(candidate_ids)
        if not surfaces and deduped_ids:
            surfaces = [
                candidate_by_id[candidate_id].surface
                for candidate_id in deduped_ids
                if candidate_id in candidate_by_id
            ]
        return deduped_ids, self._dedupe(surfaces)

    def _stringify(self, value: Any) -> str:
        if isinstance(value, list):
            return ", ".join(self._stringify(item) for item in value)
        if isinstance(value, Mapping):
            return json.dumps(dict(value), ensure_ascii=False)
        return str(value)

    def _dedupe(self, values: list[str]) -> list[str]:
        seen: set[str] = set()
        deduped: list[str] = []
        for value in values:
            if value in seen:
                continue
            seen.add(value)
            deduped.append(value)
        return deduped
