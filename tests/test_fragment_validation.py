from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.fragment import AnalysisFragment, ContextWindow, RawFragment, Span
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.fragment_validation_service import FragmentValidationService


def test_fragment_validation_detects_context_need_for_exception_clause() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )

    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text="ただし管理者アカウントはロック対象外とする。",
        base_profile=base_profile,
        document_profile=document_profile,
    )
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].analysis_fragment_id == "AF-001"
    assert reports[0].sufficient_for_ast is True
    assert "needs_previous_rule" in reports[0].needs_context
    assert reports[0].blocking_issues == []
    assert "context dependency detected" in reports[0].warning_issues
    assert "exception clause has no previous context" in reports[0].warning_issues
    assert any(suggestion.kind == "add_context" for suggestion in reports[0].suggestions)


def test_fragment_validation_detects_previous_reference_context_need() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )

    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text="上記の場合、管理者が承認する。",
        base_profile=base_profile,
        document_profile=document_profile,
    )
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].sufficient_for_ast is True
    assert reports[0].needs_context == ["needs_previous_reference"]
    assert reports[0].blocking_issues == []
    assert reports[0].warning_issues == ["context dependency detected"]


def test_fragment_validation_detects_similarity_reference_context_need() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )

    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text="同様とする。",
        base_profile=base_profile,
        document_profile=document_profile,
    )
    reports = FragmentValidationService().validate(
        analysis_fragments=analysis_fragments,
        raw_fragments=raw_fragments,
    )

    assert len(reports) == 1
    assert reports[0].sufficient_for_ast is True
    assert reports[0].needs_context == ["needs_similarity_reference"]
    assert reports[0].blocking_issues == []
    assert reports[0].warning_issues == ["context dependency detected"]


def test_fragment_validation_avoids_condition_false_positive_without_main_clause() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )

    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text="ログイン失敗の場合、",
        base_profile=base_profile,
        document_profile=document_profile,
    )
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
    assert "condition-like clause may need split" in reports[0].warning_issues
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
    assert "condition clause remained unsplit" in reports[0].blocking_issues
    assert reports[0].sufficient_for_ast is False
