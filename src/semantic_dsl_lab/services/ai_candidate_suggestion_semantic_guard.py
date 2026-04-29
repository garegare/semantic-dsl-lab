import re
from typing import Any

from semantic_dsl_lab.models.bootstrap import AICandidateInputCandidate


class AICandidateSuggestionSemanticGuard:
    _RISKY_WARNING_LABELS = {
        "reference_derived_candidate",
        "subspan_candidate",
        "granularity_candidate",
        "weak_context_word",
        "generic_surface_role",
    }
    _REPRESENTATIVE_NOTE_PATTERN = re.compile(r"(CC-[A-Za-z0-9_-]+)\s*を代表")
    _VERB_LIKE_SUFFIXES = (
        "してください",
        "できます",
        "される",
        "する",
        "した",
        "して",
        "し",
    )
    _SEPARATE_NOTE_TOKENS = (
        "別概念",
        "別の概念",
        "文脈",
        "独立",
        "別整理",
    )
    _MERGE_NOTE_TOKENS = (
        "統合",
        "同義",
        "含める",
        "alias",
        "エイリアス",
        "merge",
        "代表概念",
        "同一概念",
    )
    _CONTEXT_WARNING_LABELS = {
        "related_context_candidate",
        "weak_context_word",
    }
    _CONTEXT_RELATIONS = {
        "related_context",
        "context_of",
    }
    _CONTEXT_SURFACE_FALLBACKS = {
        "コード",
        "スクリプト",
        "使用",
        "利用",
        "安全",
        "セキュリティ",
    }

    def __init__(
        self,
        *,
        contextual_merge_blocklist: list[str] | None = None,
    ) -> None:
        self.contextual_merge_blocklist = {
            surface.strip()
            for surface in (contextual_merge_blocklist or [])
            if surface.strip()
        }

    def apply(
        self,
        suggestion_payload: dict[str, Any],
        *,
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> dict[str, Any]:
        original_review_notes = self._normalize_text_list(suggestion_payload.get("review_notes"))
        suggestion_payload["review_notes"] = list(original_review_notes)
        suggestion_payload["raw_review_notes"] = self._normalize_text_list(
            suggestion_payload.get("raw_review_notes")
        )
        original_merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        original_suggestion_type = str(suggestion_payload.get("suggestion_type") or "")
        suggestion_payload["source_candidate_ids"] = self._dedupe(
            self._candidate_ids_in_suggestion(suggestion_payload)
        )
        self._apply_representative_guard(suggestion_payload, candidate_by_id)
        self._remove_representative_from_refs(suggestion_payload, candidate_by_id)
        self._apply_verb_like_entity_guard(suggestion_payload, candidate_by_id)
        self._apply_alias_group_consistency_guard(suggestion_payload)
        self._apply_context_merge_guard(suggestion_payload, candidate_by_id)
        self._apply_risky_merge_guard(suggestion_payload, candidate_by_id)
        self._apply_note_driven_merge_guard(suggestion_payload, candidate_by_id)
        self._apply_alias_group_consistency_guard(suggestion_payload)
        notes_conflict = self._apply_review_note_consistency_guard(
            suggestion_payload,
            original_review_notes=original_review_notes,
            original_merge_candidate_ids=original_merge_candidate_ids,
            original_suggestion_type=original_suggestion_type,
        )
        self._apply_needs_human_review_note_guard(suggestion_payload)
        self._finalize_review_notes(
            suggestion_payload,
            candidate_by_id=candidate_by_id,
            original_review_notes=original_review_notes,
            notes_conflict=notes_conflict,
        )
        suggestion_payload["source_candidate_ids"] = self._dedupe(
            self._candidate_ids_in_suggestion(suggestion_payload)
        )
        return suggestion_payload

    def _apply_alias_group_consistency_guard(
        self,
        suggestion_payload: dict[str, Any],
    ) -> None:
        original_suggestion_type = suggestion_payload.get("suggestion_type")
        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )
        if original_suggestion_type == "concept_alias" and separate_candidate_ids:
            suggestion_payload["suggestion_type"] = "concept_split"
            self._flag(suggestion_payload, "alias_to_split_rewrites")
            self._append_review_note(
                suggestion_payload,
                (
                    "separate_candidate_ids を含むため "
                    "concept_alias ではなく concept_split として扱う。"
                ),
            )
        elif original_suggestion_type == "concept_group" and separate_candidate_ids:
            suggestion_payload["suggestion_type"] = "concept_split"
            self._flag(suggestion_payload, "group_to_split_rewrites")
            self._append_review_note(
                suggestion_payload,
                (
                    "separate_candidate_ids を含むため "
                    "concept_group ではなく concept_split として扱う。"
                ),
            )

        if (
            original_suggestion_type in {"concept_group", "concept_alias"}
            and not merge_candidate_ids
            and separate_candidate_ids
        ):
            suggestion_payload["suggestion_type"] = "concept_split"
            self._append_review_note(
                suggestion_payload,
                (
                    "merge_candidate_ids が空で separate_candidate_ids のみのため、"
                    "分離提案として扱う。"
                ),
            )

    def _apply_risky_merge_guard(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> None:
        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        if not merge_candidate_ids:
            return
        representative_candidate = self._resolve_representative_candidate(
            suggestion_payload, candidate_by_id
        )
        risky_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if self._is_non_contextual_risky_candidate(candidate_by_id.get(candidate_id))
        ]
        if not risky_merge_ids:
            return

        safe_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if candidate_id not in set(risky_merge_ids)
        ]
        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )
        updated_separate_ids = self._dedupe(separate_candidate_ids + risky_merge_ids)
        suggestion_payload["merge_candidate_ids"] = safe_merge_ids
        suggestion_payload["merge_candidates"] = self._candidate_surfaces(
            safe_merge_ids, candidate_by_id
        )
        suggestion_payload["separate_candidate_ids"] = updated_separate_ids
        suggestion_payload["separate_candidates"] = self._candidate_surfaces(
            updated_separate_ids, candidate_by_id
        )
        self._flag(suggestion_payload, "risky_merge_rewrites")
        if representative_candidate is None or self._is_unsuitable_representative(
            representative_candidate
        ):
            suggestion_payload["suggestion_type"] = "needs_human_review"
            return
        suggestion_payload["suggestion_type"] = "concept_split"

    def _apply_context_merge_guard(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> None:
        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        if not merge_candidate_ids:
            return
        contextual_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if self._is_contextual_candidate(candidate_by_id.get(candidate_id))
        ]
        if not contextual_merge_ids:
            return
        safe_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if candidate_id not in set(contextual_merge_ids)
        ]
        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )
        updated_separate_ids = self._dedupe(separate_candidate_ids + contextual_merge_ids)
        suggestion_payload["merge_candidate_ids"] = safe_merge_ids
        suggestion_payload["merge_candidates"] = self._candidate_surfaces(
            safe_merge_ids, candidate_by_id
        )
        suggestion_payload["separate_candidate_ids"] = updated_separate_ids
        suggestion_payload["separate_candidates"] = self._candidate_surfaces(
            updated_separate_ids, candidate_by_id
        )
        if suggestion_payload.get("suggestion_type") != "needs_human_review":
            suggestion_payload["suggestion_type"] = "concept_split"
        self._flag(suggestion_payload, "context_merge_rewrites")

    def _apply_representative_guard(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> None:
        representative_candidate = self._resolve_representative_candidate(
            suggestion_payload, candidate_by_id
        )
        if representative_candidate is None:
            return
        if not self._is_unsuitable_representative(representative_candidate):
            self._sync_representative_fields(suggestion_payload, representative_candidate)
            return

        candidate_ids = self._candidate_ids_in_suggestion(suggestion_payload)
        replacement = self._find_safer_representative(
            candidate_ids,
            candidate_by_id,
            current_candidate_id=representative_candidate.candidate_id,
        )
        if replacement is None:
            suggestion_payload["suggestion_type"] = "needs_human_review"
            self._flag(suggestion_payload, "representative_rewrites")
            self._append_review_note(
                suggestion_payload,
                "代表候補が generic/subspan 系または動詞活用形に寄るため、人間確認へ回す。",
            )
            self._sync_representative_fields(suggestion_payload, representative_candidate)
            return

        suggestion_payload["representative_candidate_id"] = replacement.candidate_id
        self._sync_representative_fields(suggestion_payload, replacement)
        self._flag(suggestion_payload, "representative_rewrites")
        self._append_review_note(
            suggestion_payload,
            "代表候補が generic/subspan 系または動詞活用形に寄るため、より安全な候補へ差し替えた。",
        )

    def _remove_representative_from_refs(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> None:
        representative_candidate_id = suggestion_payload.get("representative_candidate_id")
        if not isinstance(representative_candidate_id, str):
            return
        merge_candidate_ids = [
            candidate_id
            for candidate_id in self._normalize_candidate_id_list(
                suggestion_payload.get("merge_candidate_ids")
            )
            if candidate_id != representative_candidate_id
        ]
        separate_candidate_ids = [
            candidate_id
            for candidate_id in self._normalize_candidate_id_list(
                suggestion_payload.get("separate_candidate_ids")
            )
            if candidate_id != representative_candidate_id
        ]
        suggestion_payload["merge_candidate_ids"] = merge_candidate_ids
        suggestion_payload["merge_candidates"] = self._candidate_surfaces(
            merge_candidate_ids, candidate_by_id
        )
        suggestion_payload["separate_candidate_ids"] = separate_candidate_ids
        suggestion_payload["separate_candidates"] = self._candidate_surfaces(
            separate_candidate_ids, candidate_by_id
        )

    def _apply_review_note_consistency_guard(
        self,
        suggestion_payload: dict[str, Any],
        *,
        original_review_notes: list[str],
        original_merge_candidate_ids: list[str],
        original_suggestion_type: str,
    ) -> bool:
        if not original_review_notes:
            return False
        representative_candidate_id = suggestion_payload.get("representative_candidate_id")
        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )
        joined = "\n".join(original_review_notes)
        mismatch = False
        note_rep_match = self._REPRESENTATIVE_NOTE_PATTERN.search(joined)
        if (
            note_rep_match is not None
            and isinstance(representative_candidate_id, str)
            and note_rep_match.group(1) != representative_candidate_id
        ):
            mismatch = True
        mentions_merge = any(token in joined for token in self._MERGE_NOTE_TOKENS)
        if mentions_merge and not merge_candidate_ids and separate_candidate_ids:
            mismatch = True
        if merge_candidate_ids and any(token in joined for token in self._SEPARATE_NOTE_TOKENS):
            mismatch = True
        moved_to_separate_ids = set(original_merge_candidate_ids) & set(separate_candidate_ids)
        if mentions_merge and moved_to_separate_ids:
            mismatch = True
        if (
            mentions_merge
            and original_suggestion_type != suggestion_payload.get("suggestion_type")
            and suggestion_payload.get("suggestion_type")
            in {"concept_split", "needs_human_review"}
        ):
            mismatch = True
        if mismatch:
            self._flag(suggestion_payload, "note_consistency_warnings")
        return mismatch

    def _apply_note_driven_merge_guard(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> None:
        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        if not merge_candidate_ids:
            return
        joined = "\n".join(self._normalize_text_list(suggestion_payload.get("review_notes")))
        if not any(token in joined for token in self._SEPARATE_NOTE_TOKENS):
            return
        contextual_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if self._is_contextual_candidate(candidate_by_id.get(candidate_id))
        ]
        if not contextual_merge_ids:
            return
        safe_merge_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if candidate_id not in set(contextual_merge_ids)
        ]
        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )
        updated_separate_ids = self._dedupe(separate_candidate_ids + contextual_merge_ids)
        suggestion_payload["merge_candidate_ids"] = safe_merge_ids
        suggestion_payload["merge_candidates"] = self._candidate_surfaces(
            safe_merge_ids, candidate_by_id
        )
        suggestion_payload["separate_candidate_ids"] = updated_separate_ids
        suggestion_payload["separate_candidates"] = self._candidate_surfaces(
            updated_separate_ids, candidate_by_id
        )
        if suggestion_payload.get("suggestion_type") != "needs_human_review":
            suggestion_payload["suggestion_type"] = "concept_split"
        self._flag(suggestion_payload, "note_consistency_warnings")

    def _apply_needs_human_review_note_guard(
        self,
        suggestion_payload: dict[str, Any],
    ) -> None:
        if suggestion_payload.get("suggestion_type") != "needs_human_review":
            return
        joined = "\n".join(self._normalize_text_list(suggestion_payload.get("review_notes")))
        if not any(token in joined for token in self._MERGE_NOTE_TOKENS):
            return
        self._flag(suggestion_payload, "note_consistency_warnings")

    def _apply_verb_like_entity_guard(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> None:
        suggestion_type = suggestion_payload.get("suggestion_type")
        if suggestion_type not in {"concept_group", "concept_alias"}:
            return
        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        verb_like_ids = [
            candidate_id
            for candidate_id in merge_candidate_ids
            if self._is_verb_like_entity_candidate(candidate_by_id.get(candidate_id))
        ]
        representative_candidate = self._resolve_representative_candidate(
            suggestion_payload, candidate_by_id
        )
        representative_is_verb_like = self._is_verb_like_entity_candidate(
            representative_candidate
        )
        if not verb_like_ids and not representative_is_verb_like:
            return

        self._flag(suggestion_payload, "verb_like_entity_warnings")
        self._append_review_note(
            suggestion_payload,
            "動詞活用形に見える候補のため、entity alias としては扱わず確認対象にします。",
        )
        if verb_like_ids:
            safe_merge_ids = [
                candidate_id
                for candidate_id in merge_candidate_ids
                if candidate_id not in set(verb_like_ids)
            ]
            separate_candidate_ids = self._normalize_candidate_id_list(
                suggestion_payload.get("separate_candidate_ids")
            )
            updated_separate_ids = self._dedupe(separate_candidate_ids + verb_like_ids)
            suggestion_payload["merge_candidate_ids"] = safe_merge_ids
            suggestion_payload["merge_candidates"] = self._candidate_surfaces(
                safe_merge_ids, candidate_by_id
            )
            suggestion_payload["separate_candidate_ids"] = updated_separate_ids
            suggestion_payload["separate_candidates"] = self._candidate_surfaces(
                updated_separate_ids, candidate_by_id
            )
            suggestion_payload["suggestion_type"] = "concept_split"
        if representative_is_verb_like:
            suggestion_payload["suggestion_type"] = "needs_human_review"

    def _find_safer_representative(
        self,
        candidate_ids: list[str],
        candidate_by_id: dict[str, AICandidateInputCandidate],
        *,
        current_candidate_id: str,
    ) -> AICandidateInputCandidate | None:
        candidates = [
            candidate_by_id[candidate_id]
            for candidate_id in self._dedupe(candidate_ids)
            if candidate_id in candidate_by_id and candidate_id != current_candidate_id
        ]
        safe_candidates = [
            candidate
            for candidate in candidates
            if not self._is_unsuitable_representative(candidate)
        ]
        if not safe_candidates:
            return None
        return max(safe_candidates, key=self._representative_sort_key)

    def _representative_sort_key(
        self,
        candidate: AICandidateInputCandidate,
    ) -> tuple[int, int, int, int, int]:
        return (
            100 - len(candidate.warnings),
            1 if candidate.candidate_relation is None else 0,
            candidate.review_priority or 0,
            1 if len(candidate.surface) >= 3 else 0,
            len(candidate.surface),
        )

    def _resolve_representative_candidate(
        self,
        suggestion_payload: dict[str, Any],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> AICandidateInputCandidate | None:
        representative_candidate_id = suggestion_payload.get("representative_candidate_id")
        if (
            isinstance(representative_candidate_id, str)
            and representative_candidate_id in candidate_by_id
        ):
            return candidate_by_id[representative_candidate_id]

        source_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("source_candidate_ids")
        )
        canonical_name = suggestion_payload.get("canonical_name")
        if isinstance(canonical_name, str):
            for candidate_id in source_candidate_ids:
                candidate = candidate_by_id.get(candidate_id)
                if candidate is not None and candidate.surface == canonical_name:
                    suggestion_payload["representative_candidate_id"] = candidate.candidate_id
                    return candidate
        representative_concept_id = suggestion_payload.get("representative_concept_id")
        if isinstance(representative_concept_id, str):
            for candidate_id in source_candidate_ids:
                candidate = candidate_by_id.get(candidate_id)
                if (
                    candidate is not None
                    and candidate.suggested_concept_id == representative_concept_id
                ):
                    suggestion_payload["representative_candidate_id"] = candidate.candidate_id
                    return candidate
        return None

    def _sync_representative_fields(
        self,
        suggestion_payload: dict[str, Any],
        representative_candidate: AICandidateInputCandidate,
    ) -> None:
        suggestion_payload["representative_candidate_id"] = representative_candidate.candidate_id
        suggestion_payload["representative_concept_id"] = (
            representative_candidate.suggested_concept_id or ""
        )
        suggestion_payload["canonical_name"] = representative_candidate.surface
        suggestion_payload["type"] = representative_candidate.suggested_type or "entity"

    def _candidate_ids_in_suggestion(self, suggestion_payload: dict[str, Any]) -> list[str]:
        representative_candidate_id = suggestion_payload.get("representative_candidate_id")
        source_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("source_candidate_ids")
        )
        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )
        candidate_ids = source_candidate_ids + merge_candidate_ids + separate_candidate_ids
        if isinstance(representative_candidate_id, str) and representative_candidate_id.strip():
            candidate_ids.insert(0, representative_candidate_id)
        return candidate_ids

    def _candidate_surfaces(
        self,
        candidate_ids: list[str],
        candidate_by_id: dict[str, AICandidateInputCandidate],
    ) -> list[str]:
        return [
            candidate_by_id[candidate_id].surface
            for candidate_id in self._dedupe(candidate_ids)
            if candidate_id in candidate_by_id
        ]

    def _is_risky_candidate(self, candidate: AICandidateInputCandidate | None) -> bool:
        return self._is_non_contextual_risky_candidate(candidate) or self._is_contextual_candidate(
            candidate
        )

    def _is_non_contextual_risky_candidate(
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

    def _is_contextual_candidate(
        self,
        candidate: AICandidateInputCandidate | None,
    ) -> bool:
        if candidate is None:
            return False
        roles = set(candidate.roles)
        if "context" in roles and "object" not in roles and "action" not in roles:
            return True
        if roles and roles.issubset({"context", "target"}):
            return True
        if candidate.candidate_relation in self._CONTEXT_RELATIONS:
            return True
        if any(warning in self._CONTEXT_WARNING_LABELS for warning in candidate.warnings):
            return True
        surface = candidate.surface.strip()
        return (
            surface in self.contextual_merge_blocklist
            or surface in self._CONTEXT_SURFACE_FALLBACKS
        )

    def _finalize_review_notes(
        self,
        suggestion_payload: dict[str, Any],
        *,
        candidate_by_id: dict[str, AICandidateInputCandidate],
        original_review_notes: list[str],
        notes_conflict: bool,
    ) -> None:
        machine_notes = self._build_machine_review_notes(
            suggestion_payload,
            candidate_by_id=candidate_by_id,
            notes_conflict=notes_conflict,
            had_original_notes=bool(original_review_notes),
        )
        self._flag(suggestion_payload, "machine_notes_generated")
        should_preserve_raw_notes = bool(original_review_notes) and (
            notes_conflict or self._has_substantive_guard_flags(suggestion_payload)
        )
        if should_preserve_raw_notes:
            self._flag(suggestion_payload, "note_rewrites")
            raw_review_notes = self._normalize_text_list(suggestion_payload.get("raw_review_notes"))
            updated_raw_notes = self._dedupe(raw_review_notes + original_review_notes)
            suggestion_payload["raw_review_notes"] = updated_raw_notes
            self._flag(suggestion_payload, "raw_notes_preserved")
        else:
            suggestion_payload["raw_review_notes"] = self._normalize_text_list(
                suggestion_payload.get("raw_review_notes")
            )
        suggestion_payload["review_notes"] = machine_notes

    def _build_machine_review_notes(
        self,
        suggestion_payload: dict[str, Any],
        *,
        candidate_by_id: dict[str, AICandidateInputCandidate],
        notes_conflict: bool,
        had_original_notes: bool,
    ) -> list[str]:
        notes: list[str] = []
        representative_candidate = self._resolve_representative_candidate(
            suggestion_payload, candidate_by_id
        )
        representative_surface = (
            representative_candidate.surface
            if representative_candidate is not None
            else str(suggestion_payload.get("canonical_name") or "代表候補")
        )
        notes.append(f"代表候補は {representative_surface} です。")

        merge_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("merge_candidate_ids")
        )
        if merge_candidate_ids:
            merge_surfaces = self._candidate_surfaces(merge_candidate_ids, candidate_by_id)
            notes.append(
                f"{'、'.join(merge_surfaces)} は同一概念/alias/統合候補として扱います。"
            )

        separate_candidate_ids = self._normalize_candidate_id_list(
            suggestion_payload.get("separate_candidate_ids")
        )
        if separate_candidate_ids:
            context_ids = [
                candidate_id
                for candidate_id in separate_candidate_ids
                if self._is_contextual_candidate(candidate_by_id.get(candidate_id))
            ]
            risky_ids = [
                candidate_id
                for candidate_id in separate_candidate_ids
                if candidate_id not in set(context_ids)
                and self._is_non_contextual_risky_candidate(candidate_by_id.get(candidate_id))
            ]
            other_ids = [
                candidate_id
                for candidate_id in separate_candidate_ids
                if candidate_id not in set(context_ids) and candidate_id not in set(risky_ids)
            ]
            if risky_ids:
                notes.append(
                    f"{'、'.join(self._candidate_surfaces(risky_ids, candidate_by_id))} は "
                    "subspan/granularity 候補のため、merge ではなく separate として扱います。"
                )
            if context_ids:
                notes.append(
                    f"{'、'.join(self._candidate_surfaces(context_ids, candidate_by_id))} は "
                    "文脈語または利用文脈候補のため、merge ではなく separate として扱います。"
                )
            if other_ids:
                notes.append(
                    f"{'、'.join(self._candidate_surfaces(other_ids, candidate_by_id))} は "
                    "別概念候補のため separate として扱います。"
                )

        guard_reasons = self._guard_reason_notes(suggestion_payload)
        notes.extend(guard_reasons)
        if notes_conflict:
            notes.append(
                "補正後の fields と矛盾する LLM note は表示用 review_notes から外し、"
                "raw_review_notes に退避しました。"
            )
        elif had_original_notes and self._normalize_text_list(
            suggestion_payload.get("raw_review_notes")
        ):
            notes.append("補正前の LLM note は raw_review_notes に退避しました。")
        return self._dedupe(notes)

    def _guard_reason_notes(self, suggestion_payload: dict[str, Any]) -> list[str]:
        flags = suggestion_payload.get("_semantic_guard_flags")
        if not isinstance(flags, list):
            return []
        notes: list[str] = []
        if "alias_to_split_rewrites" in flags:
            notes.append(
                "separate 候補を含むため、concept_alias ではなく "
                "concept_split として扱います。"
            )
        if "group_to_split_rewrites" in flags:
            notes.append(
                "separate 候補を含むため、concept_group ではなく "
                "concept_split として扱います。"
            )
        if "representative_rewrites" in flags:
            notes.append("代表候補は safer candidate に補正しました。")
        if "verb_like_entity_warnings" in flags:
            notes.append("動詞活用形に見える候補を含むため、人間確認寄りの扱いを優先します。")
        if suggestion_payload.get("suggestion_type") == "needs_human_review":
            notes.append("自動統合は確定せず、人間確認が必要です。")
        return notes

    def _has_substantive_guard_flags(self, suggestion_payload: dict[str, Any]) -> bool:
        flags = suggestion_payload.get("_semantic_guard_flags")
        if not isinstance(flags, list):
            return False
        return any(flag != "machine_notes_generated" for flag in flags)

    def _is_verb_like_entity_candidate(
        self,
        candidate: AICandidateInputCandidate | None,
    ) -> bool:
        if candidate is None or candidate.suggested_type != "entity":
            return False
        surface = candidate.surface.strip()
        if not surface or surface in {"アクセス", "管理"}:
            return False
        if "action" in candidate.roles or candidate.candidate_relation is not None:
            return False
        return any(surface.endswith(suffix) for suffix in self._VERB_LIKE_SUFFIXES)

    def _is_unsuitable_representative(
        self,
        candidate: AICandidateInputCandidate | None,
    ) -> bool:
        return self._is_risky_candidate(candidate) or self._is_verb_like_entity_candidate(
            candidate
        )

    def _flag(self, suggestion_payload: dict[str, Any], flag: str) -> None:
        flags = suggestion_payload.setdefault("_semantic_guard_flags", [])
        if flag not in flags:
            flags.append(flag)

    def _append_review_note(self, suggestion_payload: dict[str, Any], note: str) -> None:
        review_notes = self._normalize_text_list(suggestion_payload.get("review_notes"))
        if note not in review_notes:
            review_notes.append(note)
        suggestion_payload["review_notes"] = review_notes

    def _normalize_text_list(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [str(item) for item in value if str(item).strip()]
        return [str(value)]

    def _normalize_candidate_id_list(self, value: Any) -> list[str]:
        if isinstance(value, str):
            return [value]
        if not isinstance(value, list):
            return []
        return [str(item) for item in value if str(item).strip()]

    def _dedupe(self, items: list[str]) -> list[str]:
        seen: set[str] = set()
        deduped: list[str] = []
        for item in items:
            if item in seen:
                continue
            seen.add(item)
            deduped.append(item)
        return deduped
