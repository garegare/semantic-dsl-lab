from semantic_dsl_lab.models.fragment import AnalysisFragment, ContextWindow, RawFragment, Span
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.fragment_validation_service import FragmentValidationService
from tests.resource_paths import TEST_RESOURCES_DIR


def create_fragments(source_text: str) -> tuple[list[RawFragment], list[AnalysisFragment]]:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(
        TEST_RESOURCES_DIR / "profiles" / "base_profile.json"
    )
    document_profile = profile_repository.load_document(
        TEST_RESOURCES_DIR / "profiles" / "domains" / "login_spec_profile.json"
    )
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=source_text)
    return FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=base_profile,
        document_profile=document_profile,
    )


def test_fragment_validation_detects_context_need_for_exception_clause() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "ただし管理者アカウントはロック対象外とする。"
    )
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].analysis_fragment_id == "AF-0001"
    assert reports[0].sufficient_for_ast is True
    assert "needs_previous_rule" in [issue.error_label for issue in reports[0].needs_context]
    assert reports[0].blocking_issues == []
    assert "context dependency detected" in [
        issue.error_label for issue in reports[0].warning_issues
    ]
    assert "unresolved_exception_scope" in [
        issue.error_label for issue in reports[0].warning_issues
    ]
    assert any(suggestion.kind == "add_context" for suggestion in reports[0].suggestions)


def test_fragment_validation_detects_previous_reference_context_need() -> None:
    raw_fragments, analysis_fragments = create_fragments("上記の場合、管理者が承認する。")
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].sufficient_for_ast is True
    assert [issue.error_label for issue in reports[0].needs_context] == [
        "needs_previous_reference"
    ]
    assert reports[0].blocking_issues == []
    assert [issue.error_label for issue in reports[0].warning_issues] == [
        "context dependency detected",
        "unresolved_previous_reference",
    ]


def test_fragment_validation_detects_demonstrative_reference_context_need() -> None:
    raw_fragments, analysis_fragments = create_fragments("当該ユーザーを承認する。")
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert [issue.error_label for issue in reports[0].needs_context] == [
        "needs_previous_reference"
    ]
    assert "unresolved_previous_reference" in [
        issue.error_label for issue in reports[0].warning_issues
    ]
    assert any(
        suggestion.message.startswith("参照語が指す前文や見出し")
        for suggestion in reports[0].suggestions
    )


def test_fragment_validation_detects_similarity_reference_context_need() -> None:
    raw_fragments, analysis_fragments = create_fragments("同様とする。")
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].sufficient_for_ast is True
    assert [issue.error_label for issue in reports[0].needs_context] == [
        "needs_similarity_reference"
    ]
    assert reports[0].blocking_issues == []
    assert [issue.error_label for issue in reports[0].warning_issues] == [
        "context dependency detected",
        "unresolved_similarity_reference",
    ]


def test_fragment_validation_avoids_condition_false_positive_without_main_clause() -> None:
    raw_fragments, analysis_fragments = create_fragments("ログイン失敗の場合、")
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].blocking_issues == []
    assert reports[0].sufficient_for_ast is True
    assert reports[0].warning_issues == []


def test_fragment_validation_marks_weak_condition_tail_as_warning() -> None:
    raw_fragments = [
        RawFragment(
            fragment_id="F-001",
            source_ref="S1",
            text="ログイン失敗の場合、詳細。",
            span=Span(start=0, end=13),
            document_profile_id="login-spec-profile",
            base_profile_version="2026-04-26",
            sequence=1,
        )
    ]
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-001",
            source_ref="S1",
            text="ログイン失敗の場合、詳細。",
            raw_fragment_ids=["F-001"],
            context_window=ContextWindow(),
        )
    ]
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].blocking_issues == []
    assert "condition-like clause may need split" in [
        issue.error_label for issue in reports[0].warning_issues
    ]
    assert reports[0].sufficient_for_ast is True


def test_fragment_validation_marks_clear_unsplit_condition_as_blocking() -> None:
    raw_fragments = [
        RawFragment(
            fragment_id="F-001",
            source_ref="S1",
            text="ログイン失敗の場合、システムは通知する。",
            span=Span(start=0, end=19),
            document_profile_id="login-spec-profile",
            base_profile_version="2026-04-26",
            sequence=1,
        )
    ]
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-001",
            source_ref="S1",
            text="ログイン失敗の場合、システムは通知する。",
            raw_fragment_ids=["F-001"],
            context_window=ContextWindow(),
        )
    ]
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert "condition clause remained unsplit" in [
        issue.error_label for issue in reports[0].blocking_issues
    ]
    assert reports[0].sufficient_for_ast is False


def test_fragment_validation_marks_parallel_clause_as_split_warning() -> None:
    raw_fragments = [
        RawFragment(
            fragment_id="F-001",
            source_ref="S1",
            text="管理者は承認し、通知する。",
            span=Span(start=0, end=14),
            document_profile_id="login-spec-profile",
            base_profile_version="2026-04-26",
            sequence=1,
        )
    ]
    analysis_fragments = [
        AnalysisFragment(
            fragment_id="AF-001",
            source_ref="S1",
            text="管理者は承認し、通知する。",
            raw_fragment_ids=["F-001"],
            context_window=ContextWindow(),
        )
    ]
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert "parallel clause may need split" in [
        issue.error_label for issue in reports[0].warning_issues
    ]
    assert reports[0].sufficient_for_ast is True


def test_fragment_validation_marks_nested_list_without_parent_as_blocking() -> None:
    source_text = "  - 子項目は管理者が承認する。"
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=source_text)
    raw_fragments, analysis_fragments = create_fragments(source_text)

    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        document_blocks=parse_result.blocks,
    )

    assert [issue.error_label for issue in reports[0].blocking_issues] == [
        "missing_list_parent_context"
    ]
    assert reports[0].sufficient_for_ast is False


def test_fragment_validation_marks_table_without_header_context_as_warning() -> None:
    source_text = "| 項目 | 値 |\n| 失敗回数 | 5 |\n"
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=source_text)
    raw_fragments, analysis_fragments = create_fragments(source_text)

    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        document_blocks=parse_result.blocks,
    )

    assert "missing_table_header_context" in [
        issue.error_label for issue in reports[0].warning_issues
    ]


def test_fragment_validation_marks_note_scope_as_ambiguous_without_previous_context() -> None:
    source_text = "> ただし管理者アカウントは対象外とする。"
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=source_text)
    raw_fragments, analysis_fragments = create_fragments(source_text)

    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
        document_blocks=parse_result.blocks,
    )

    assert "ambiguous_note_scope" in [
        issue.error_label for issue in reports[0].warning_issues
    ]
