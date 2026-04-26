from semantic_dsl_lab.config import RESOURCES_DIR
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
