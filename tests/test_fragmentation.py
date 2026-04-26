from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.fragment_service import FragmentService


def test_fragment_service_splits_condition_and_rejoins_analysis_fragment() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )

    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
        base_profile=base_profile,
        document_profile=document_profile,
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ログイン失敗が5回連続した場合、",
        "システムはアカウントをロックする。",
    ]
    assert raw_fragments[0].parent_fragment_id == raw_fragments[1].parent_fragment_id
    assert [decision.rule_id for decision in raw_fragments[0].split_decisions] == ["BP-002"]
    assert raw_fragments[0].split_decisions[0].priority == 40
    assert raw_fragments[0].split_decisions[0].confidence == 0.9
    assert len(analysis_fragments) == 1
    assert analysis_fragments[0].text == (
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
    )
    assert analysis_fragments[0].raw_fragment_ids == ["F-001", "F-002"]


def test_fragment_service_splits_state_condition_and_sets_context_window() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )

    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text=(
            "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
            "ロックされたアカウントは、管理者がロック解除できる。"
        ),
        base_profile=base_profile,
        document_profile=document_profile,
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ログイン失敗が5回連続した場合、",
        "システムはアカウントをロックする。",
        "ロックされたアカウントは、",
        "管理者がロック解除できる。",
    ]
    assert [fragment.text for fragment in analysis_fragments] == [
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
        "ロックされたアカウントは、管理者がロック解除できる。",
    ]
    assert analysis_fragments[0].context_window.next_fragment_id == "AF-002"
    assert analysis_fragments[1].context_window.prev_fragment_id == "AF-001"


def test_fragment_service_splits_exception_clause_by_profile_rule() -> None:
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

    assert [fragment.text for fragment in raw_fragments] == [
        "ただし管理者アカウントは",
        "ロック対象外とする。",
    ]
    assert [decision.rule_id for decision in raw_fragments[0].split_decisions] == ["FP-001"]
    assert len(analysis_fragments) == 1
    assert analysis_fragments[0].text == "ただし管理者アカウントはロック対象外とする。"


def test_fragment_service_supports_tokini_condition_marker() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )

    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text="ログインに成功したとき、システムは最終ログイン日時を更新する。",
        base_profile=base_profile,
        document_profile=document_profile,
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ログインに成功したとき、",
        "システムは最終ログイン日時を更新する。",
    ]
    assert [decision.rule_id for decision in raw_fragments[0].split_decisions] == ["BP-002"]
    assert analysis_fragments[0].raw_fragment_ids == ["F-001", "F-002"]
