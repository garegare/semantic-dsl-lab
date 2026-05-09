import re

from semantic_dsl_lab.models.document_block import DocumentBlock
from semantic_dsl_lab.models.fragment import (
    AnalysisFragment,
    FragmentValidationReport,
    FragmentValidationSuggestion,
    RawFragment,
)
from semantic_dsl_lab.models.validation_issue import FragmentNeedsContextLabel, ValidationIssue


class FragmentValidationService:
    """fragment の文脈不足と改善候補を検証する service。"""

    NEEDS_CONTEXT_PATTERNS: dict[FragmentNeedsContextLabel, str] = {
        "needs_previous_rule": r"^ただし",
        "needs_previous_reference": r"(上記|前記|当該|この場合|その場合)",
        "needs_similarity_reference": r"同様",
        "needs_exception_scope": r"(対象外|を除く|を除き|除いた場合)",
    }
    CONDITION_PATTERN = r"(場合|とき|時|際|なら)(、|は、|は)"
    PARALLEL_PREDICATE_PATTERN = (
        r"(.+し、.+(する|される|できる|してください|しなければならない|してはならない))"
    )
    ACTOR_PATTERN = r"(システム|管理者|ユーザー|利用者|担当者)"
    ACTION_PATTERN = r"(できる|する|更新する|ロックする|解除する|表示する|拒否する|記録する)"
    OBJECT_ACTION_PATTERN = (
        r".+(を|に).+(する|更新する|ロックする|解除する|表示する|拒否する|記録する)"
    )

    @classmethod
    def _detect_needs_context(cls, fragment: AnalysisFragment) -> list[ValidationIssue]:
        """照応や例外参照がある fragment を検出する。"""
        return [
            ValidationIssue(error_label=name, severity="needs_context")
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
    def _has_parallel_predicate_clause(cls, fragment: AnalysisFragment) -> bool:
        text = fragment.text.strip()
        if "、" not in text:
            return False
        return re.search(cls.PARALLEL_PREDICATE_PATTERN, text) is not None

    @classmethod
    def _build_suggestions(
        cls,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        needs_context: list[ValidationIssue],
        document_blocks: dict[str, DocumentBlock],
    ) -> tuple[
        list[ValidationIssue],
        list[ValidationIssue],
        list[FragmentValidationSuggestion],
    ]:
        """blocking/warning issue と改善候補をまとめる。"""
        blocking_issues: list[ValidationIssue] = []
        warning_issues: list[ValidationIssue] = []
        suggestions: list[FragmentValidationSuggestion] = []
        needs_context_labels = {issue.error_label for issue in needs_context}
        source_block = (
            document_blocks.get(fragment.source_block_ids[0])
            if fragment.source_block_ids
            else None
        )

        if needs_context:
            warning_issues.append(
                ValidationIssue(
                    error_label="context dependency detected",
                    severity="warning",
                )
            )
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
            blocking_issues.append(
                ValidationIssue(
                    error_label="condition clause remained unsplit",
                    severity="blocking",
                )
            )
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
            warning_issues.append(
                ValidationIssue(
                    error_label="condition-like clause may need split",
                    severity="warning",
                )
            )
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

        if len(raw_fragments) == 1 and cls._has_parallel_predicate_clause(fragment):
            warning_issues.append(
                ValidationIssue(
                    error_label="parallel clause may need split",
                    severity="warning",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="split_fragment",
                    message="並列述語の境界を split して rule を分けるべきか review で確認する",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="improve_profile",
                    message="並列節を raw_fragment 単位へ分ける profile rule の追加可否を確認する",
                )
            )

        if len(raw_fragments) > 1 and not any(
            raw_fragment.split_decisions for raw_fragment in raw_fragments
        ):
            warning_issues.append(
                ValidationIssue(
                    error_label="merge happened without explicit split rationale",
                    severity="warning",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="improve_profile",
                    message="split rationale が残るよう profile rule か trace を補強する",
                )
            )

        if (
            fragment.context_window.prev_fragment_id is None
            and "needs_previous_rule" in needs_context_labels
        ):
            warning_issues.append(
                ValidationIssue(
                    error_label="unresolved_exception_scope",
                    severity="warning",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="add_context",
                    message="例外節の前文を context window に含めて review 対象にする",
                )
            )

        if (
            fragment.context_window.prev_fragment_id is None
            and "needs_previous_reference" in needs_context_labels
        ):
            warning_issues.append(
                ValidationIssue(
                    error_label="unresolved_previous_reference",
                    severity="warning",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="add_context",
                    message="参照語が指す前文や見出しを context window に追加して review へ渡す",
                )
            )
        if "needs_similarity_reference" in needs_context_labels:
            warning_issues.append(
                ValidationIssue(
                    error_label="unresolved_similarity_reference",
                    severity="warning",
                )
            )
        if "needs_exception_scope" in needs_context_labels:
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="add_context",
                    message="例外句がどの rule に掛かるか判定できる前文を review に併記する",
                )
            )

        if (
            source_block is not None
            and source_block.block_type == "list_item"
            and source_block.depth > 0
            and source_block.parent_block_id is None
        ):
            blocking_issues.append(
                ValidationIssue(
                    error_label="missing_list_parent_context",
                    severity="blocking",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="add_context",
                    message="ネスト list の親項目を block context と trace に残す",
                )
            )

        if source_block is not None and source_block.block_type == "table_cell":
            table_block_id = source_block.metadata.get("table_block_id")
            table_block = (
                document_blocks.get(table_block_id) if table_block_id is not None else None
            )
            if (
                source_block.metadata.get("cell_role") == "body"
                and table_block is not None
                and table_block.metadata.get("has_header", "false") != "true"
            ):
                warning_issues.append(
                    ValidationIssue(
                        error_label="missing_table_header_context",
                        severity="warning",
                    )
                )
                suggestions.append(
                    FragmentValidationSuggestion(
                        kind="improve_profile",
                        message="table header 行を parser metadata と review に残す",
                    )
                )

        if (
            source_block is not None
            and source_block.block_type == "note"
            and fragment.context_window.prev_fragment_id is None
        ):
            warning_issues.append(
                ValidationIssue(
                    error_label="ambiguous_note_scope",
                    severity="warning",
                )
            )
            suggestions.append(
                FragmentValidationSuggestion(
                    kind="add_context",
                    message="note の適用範囲となる前文または section を review に併記する",
                )
            )

        return blocking_issues, warning_issues, suggestions

    def validate(
        self,
        analysis_fragments: list[AnalysisFragment],
        raw_fragments: list[RawFragment],
        document_blocks: list[DocumentBlock] | None = None,
    ) -> list[FragmentValidationReport]:
        """analysis_fragment ごとに AST 前段の妥当性を検証する。"""
        raw_by_id = {fragment.fragment_id: fragment for fragment in raw_fragments}
        block_by_id = {
            block.block_id: block for block in (document_blocks or [])
        }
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
                block_by_id,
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
