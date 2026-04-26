import re

from semantic_dsl_lab.models.fragment import (
    AnalysisFragment,
    FragmentValidationReport,
    FragmentValidationSuggestion,
    RawFragment,
)


class FragmentValidationService:
    """fragment の文脈不足と改善候補を検証する service。"""

    NEEDS_CONTEXT_PATTERNS = {
        "needs_previous_rule": r"^ただし",
        "needs_previous_reference": r"上記",
        "needs_similarity_reference": r"同様",
        "needs_exception_scope": r"対象外",
    }
    CONDITION_PATTERN = r"(場合|とき|時|際|なら)(、|は、|は)"
    ACTOR_PATTERN = r"(システム|管理者|ユーザー|利用者|担当者)"
    ACTION_PATTERN = r"(できる|する|更新する|ロックする|解除する|表示する|拒否する|記録する)"
    OBJECT_ACTION_PATTERN = (
        r".+(を|に).+(する|更新する|ロックする|解除する|表示する|拒否する|記録する)"
    )

    @classmethod
    def _detect_needs_context(cls, fragment: AnalysisFragment) -> list[str]:
        """照応や例外参照がある fragment を検出する。"""
        return [
            name
            for name, pattern in cls.NEEDS_CONTEXT_PATTERNS.items()
            if re.search(pattern, fragment.text)
        ]

    @classmethod
    def _has_main_clause(cls, text: str) -> bool:
        """条件節の後ろに処理本体らしい節があるかを判定する。"""
        if re.search(cls.OBJECT_ACTION_PATTERN, text):
            return True
        if re.search(rf"{cls.ACTOR_PATTERN}.+(は|が).+{cls.ACTION_PATTERN}", text):
            return True
        return re.search(cls.ACTION_PATTERN, text) is not None

    @classmethod
    def _classify_unsplit_condition_clause(
        cls,
        fragment: AnalysisFragment,
    ) -> str | None:
        """未分割の条件節を blocking / warning のどちらで扱うか返す。"""
        match = re.search(
            rf"(?P<condition>.+?{cls.CONDITION_PATTERN})(?P<main_clause>.+)",
            fragment.text,
        )
        if match is None:
            return None

        main_clause = match.group("main_clause").strip()
        if len(main_clause) < 3:
            return None
        if cls._has_main_clause(main_clause):
            return "blocking"
        return "warning"

    @classmethod
    def _build_suggestions(
        cls,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        needs_context: list[str],
    ) -> tuple[list[str], list[str], list[FragmentValidationSuggestion]]:
        """blocking/warning issue と改善候補をまとめる。"""
        blocking_issues: list[str] = []
        warning_issues: list[str] = []
        suggestions: list[FragmentValidationSuggestion] = []

        if needs_context:
            warning_issues.append("context dependency detected")
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="add_context",
                    message="前後 fragment を review と trace に出して解釈根拠を補う",
                )
            )

        unsplit_condition_level = None
        if len(raw_fragments) == 1:
            unsplit_condition_level = cls._classify_unsplit_condition_clause(fragment)
        if unsplit_condition_level == "blocking":
            blocking_issues.append("condition clause remained unsplit")
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="split_fragment",
                    message="条件節の split rule を profile に追加または調整する",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="improve_profile",
                    message="document_profile に条件節パターンを追加して raw_fragment 化する",
                )
            )
        elif unsplit_condition_level == "warning":
            warning_issues.append("condition-like clause may need split")
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="split_fragment",
                    message="条件節の後続節が弱いので split 要否を review で確認する",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="improve_profile",
                    message="profile 追加前に ValidationSet で誤検出しないか確認する",
                )
            )

        if len(raw_fragments) > 1 and not any(
            raw_fragment.split_decisions for raw_fragment in raw_fragments
        ):
            warning_issues.append("merge happened without explicit split rationale")
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="improve_profile",
                    message="split rationale が残るよう profile rule か trace を補強する",
                )
            )

        if (
            fragment.context_window.prev_fragment_id is None
            and "needs_previous_rule" in needs_context
        ):
            warning_issues.append("unresolved_exception_scope")
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="add_context",
                    message="例外節の前文を context window に含めて review 対象にする",
                )
            )

        if (
            fragment.context_window.prev_fragment_id is None
            and "needs_previous_reference" in needs_context
        ):
            warning_issues.append("unresolved_previous_reference")
        if "needs_similarity_reference" in needs_context:
            warning_issues.append("unresolved_similarity_reference")

        return blocking_issues, warning_issues, suggestions

    def validate(
        self,
        analysis_fragments: list[AnalysisFragment],
        raw_fragments: list[RawFragment],
    ) -> list[FragmentValidationReport]:
        """analysis_fragment ごとに AST 前段の妥当性を検証する。"""
        raw_by_id = {fragment.fragment_id: fragment for fragment in raw_fragments}
        reports: list[FragmentValidationReport] = []

        for fragment in analysis_fragments:
            fragment_raw_fragments = [
                raw_by_id[fragment_id]
                for fragment_id in fragment.raw_fragment_ids
                if fragment_id in raw_by_id
            ]
            needs_context = self._detect_needs_context(fragment)
            blocking_issues, warning_issues, suggestions = self._build_suggestions(
                fragment,
                fragment_raw_fragments,
                needs_context,
            )
            reports.append(
                FragmentValidationReport(
                    analysis_fragment_id=fragment.fragment_id,
                    raw_fragment_ids=fragment.raw_fragment_ids,
                    sufficient_for_ast=not blocking_issues,
                    needs_context=needs_context,
                    blocking_issues=blocking_issues,
                    warning_issues=warning_issues,
                    suggestions=suggestions,
                )
            )

        return reports
