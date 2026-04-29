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
        normalized = self._coerce_to_batch_like(payload)
        suggestions_payload = normalized.get("suggestions", [])
        if not isinstance(suggestions_payload, list):
            return {
                "batch_id": str(normalized.get("batch_id") or f"AISB-{review_input.input_id}"),
                "input_id": review_input.input_id,
                "group_id": review_input.group_id,
                "suggestions": suggestions_payload,
            }

        candidate_by_id = {
            candidate.candidate_id: candidate for candidate in review_input.candidates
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
                    review_input=review_input,
                    candidate_by_id=candidate_by_id,
                )
            )
        return batch

    def _coerce_to_batch_like(self, payload: Any) -> dict[str, Any]:
        if isinstance(payload, list):
            if not payload:
                return {"suggestions": []}
            if all(isinstance(item, dict) and "suggestion_id" in item for item in payload):
                return {"suggestions": payload}
            if len(payload) == 1 and isinstance(payload[0], dict):
                return payload[0]
            return {"suggestions": payload}
        if isinstance(payload, dict):
            if "suggestions" in payload:
                return payload
            if "suggestion_id" in payload or "canonical_name" in payload:
                return {"suggestions": [payload]}
            return payload
        return {"suggestions": payload}

    def _repair_suggestion_payload(
        self,
        suggestion_payload: dict[str, Any],
        *,
        suggestion_index: int,
        review_input: AICandidateReviewInput,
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
            repaired["type"] = self._infer_candidate_type(repaired, review_input, candidate_by_id)

        if "review_notes" in repaired:
            repaired["review_notes"] = self._normalize_text_list(repaired["review_notes"])
        if "evidence" in repaired:
            repaired["evidence"] = self._normalize_evidence(repaired["evidence"])

        repaired["status"] = self._normalize_status(repaired.get("status"))
        repaired["suggestion_id"] = str(
            repaired.get("suggestion_id") or f"{review_input.input_id}-S{suggestion_index:03d}"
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
        return repaired

    def _infer_candidate_type(
        self,
        suggestion_payload: Mapping[str, Any],
        review_input: AICandidateReviewInput,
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
            for candidate in review_input.candidates:
                if (
                    candidate.suggested_concept_id == representative_concept_id
                    and candidate.suggested_type
                ):
                    return candidate.suggested_type
        for candidate in review_input.candidates:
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
