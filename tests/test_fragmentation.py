from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment
from semantic_dsl_lab.models.profile import BaseProfile, DocumentProfile, FragmentRule
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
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


def test_fragment_service_splits_condition_and_rejoins_analysis_fragment() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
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
    assert analysis_fragments[0].raw_fragment_ids == ["F-0001", "F-0002"]
    assert analysis_fragments[0].source_block_ids == ["B-001"]


def test_fragment_service_splits_state_condition_and_sets_context_window() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
        "ロックされたアカウントは、管理者がロック解除できる。"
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
    assert analysis_fragments[0].context_window.next_fragment_id == "AF-0002"
    assert analysis_fragments[1].context_window.prev_fragment_id == "AF-0001"


def test_fragment_service_splits_exception_clause_by_profile_rule() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "ただし管理者アカウントはロック対象外とする。"
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ただし管理者アカウントは",
        "ロック対象外とする。",
    ]
    assert [decision.rule_id for decision in raw_fragments[0].split_decisions] == ["FP-001"]
    assert len(analysis_fragments) == 1
    assert analysis_fragments[0].text == "ただし管理者アカウントはロック対象外とする。"


def test_fragment_service_supports_tokini_condition_marker() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "ログインに成功したとき、システムは最終ログイン日時を更新する。"
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ログインに成功したとき、",
        "システムは最終ログイン日時を更新する。",
    ]
    assert [decision.rule_id for decision in raw_fragments[0].split_decisions] == ["BP-002"]
    assert analysis_fragments[0].raw_fragment_ids == ["F-0001", "F-0002"]


def test_fragment_service_splits_mid_sentence_exception_into_separate_analysis_unit() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする、"
        "ただし管理者アカウントは対象外とする。"
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ログイン失敗が5回連続した場合、",
        "システムはアカウントをロックする、",
        "ただし管理者アカウントは",
        "対象外とする。",
    ]
    assert [fragment.text for fragment in analysis_fragments] == [
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする、",
        "ただし管理者アカウントは対象外とする。",
    ]
    assert analysis_fragments[0].context_window.next_fragment_id == "AF-0002"
    assert analysis_fragments[1].context_window.prev_fragment_id == "AF-0001"


def test_fragment_service_splits_exclusion_clause_without_merging_it_into_previous_rule() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "システムは通知する、保守アカウントを除き、監査ログを記録する。"
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "システムは通知する、",
        "保守アカウントを除き、",
        "監査ログを記録する。",
    ]
    assert [fragment.text for fragment in analysis_fragments] == [
        "システムは通知する、",
        "保守アカウントを除き、監査ログを記録する。",
    ]


def test_fragment_service_inherits_heading_path_from_document_block() -> None:
    raw_fragments, analysis_fragments = create_fragments(
        "## ログイン機能\n- ログイン失敗が5回連続した場合、システムはアカウントをロックする。"
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ログイン失敗が5回連続した場合、",
        "システムはアカウントをロックする。",
    ]
    assert raw_fragments[0].heading_path == ["ログイン機能"]
    assert analysis_fragments[0].heading_path == ["ログイン機能"]


def test_fragment_service_respects_disabled_document_block_split_rule() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text="ログインする。記録する。",
    )
    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=BaseProfile(
            profile_id="base",
            rules=[],
        ),
        document_profile=DocumentProfile(
            profile_id="doc",
            extends="base",
            rules=[],
        ),
    )

    assert [fragment.text for fragment in raw_fragments] == ["ログインする。記録する。"]
    assert [fragment.text for fragment in analysis_fragments] == ["ログインする。記録する。"]


def test_fragment_service_applies_document_block_split_rule() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text="ログインする。記録する。",
    )
    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=BaseProfile(
            profile_id="base",
            rules=[],
        ),
        document_profile=DocumentProfile(
            profile_id="doc",
            extends="base",
            rules=[
                FragmentRule(
                    rule_id="DB-001",
                    action="add",
                    pattern="。$",
                    effect="split_sentence",
                    target_layer="document_block",
                    priority=10,
                    confidence=0.99,
                )
            ],
        ),
    )

    assert [fragment.text for fragment in raw_fragments] == ["ログインする。", "記録する。"]
    assert [fragment.text for fragment in analysis_fragments] == ["ログインする。", "記録する。"]


def test_fragment_service_respects_disabled_exception_split_for_heuristics() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text="ただし管理者アカウントは対象外とする。",
    )
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(
        TEST_RESOURCES_DIR / "profiles" / "base_profile.json"
    )
    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=base_profile,
        document_profile=DocumentProfile(
            profile_id="doc",
            extends="base_profile",
            rules=[
                FragmentRule(
                    rule_id="DIS-001",
                    action="disable",
                    pattern="^ただし.+?は(?:、)?",
                    effect="split_as_exception",
                    target_layer="raw_fragment",
                )
            ],
        ),
    )

    assert [fragment.text for fragment in raw_fragments] == [
        "ただし管理者アカウントは対象外とする。"
    ]
    assert [fragment.text for fragment in analysis_fragments] == [
        "ただし管理者アカウントは対象外とする。"
    ]
