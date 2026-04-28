from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.services.parse_service import ParseService


def _fragment(text: str) -> AnalysisFragment:
    return AnalysisFragment(
        fragment_id="AF-001",
        source_ref="S1",
        text=text,
        raw_fragment_ids=["F-001"],
        source_block_ids=["B-001"],
    )


def test_parse_service_heuristic_extracts_tokens_and_predicates() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("token を共有しないでください。")
    )

    assert result.backend == "heuristic"
    assert [token.surface for token in result.tokens] == [
        "token",
        "を",
        "共有しないでください",
        "。",
    ]
    assert result.tokens[0].lemma == "token"
    assert result.tokens[2].lemma == "共有する"
    assert result.tokens[2].pos == "verb"
    assert {"negative", "sahen"} <= set(result.tokens[2].features)
    assert any(
        chunk.lemma == "共有する" and chunk.chunk_type == "predicate"
        for chunk in result.chunks
    )
    assert any(
        role.role == "action" and role.lemma == "共有する" for role in result.shallow_roles
    )


def test_parse_service_heuristic_marks_conditional_predicate_features() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("漏えいした場合は secret を取り消してください。")
    )

    assert [token.surface for token in result.tokens] == [
        "漏えいした場合",
        "は",
        "secret",
        "を",
        "取り消してください",
        "。",
    ]
    assert result.tokens[0].lemma == "漏えいする"
    assert result.tokens[0].pos == "verb"
    assert {"past", "conditional", "sahen"} <= set(result.tokens[0].features)
    assert result.tokens[4].lemma == "取り消す"
    assert result.tokens[4].pos == "verb"
    assert any(role.role == "event" and role.lemma == "漏えいする" for role in result.shallow_roles)


def test_parse_service_heuristic_normalizes_sahen_and_compound_targets() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("管理者アカウントを監査ログに記録してください。")
    )

    assert [token.surface for token in result.tokens] == [
        "管理者アカウント",
        "を",
        "監査ログ",
        "に",
        "記録してください",
        "。",
    ]
    assert result.tokens[0].lemma == "管理者アカウント"
    assert result.tokens[2].lemma == "監査ログ"
    assert result.tokens[4].lemma == "記録する"


def test_parse_service_heuristic_builds_noun_chunks_and_shallow_roles() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("認証資格情報を共有しないでください。")
    )

    chunk_by_surface = {chunk.surface: chunk for chunk in result.chunks}

    assert "認証資格情報" in chunk_by_surface
    assert chunk_by_surface["認証資格情報"].chunk_type == "noun_chunk"
    assert chunk_by_surface["認証資格情報"].score >= 0.35
    assert any(
        role.role == "object" and role.surface == "認証資格情報"
        for role in result.shallow_roles
    )
    assert any(
        role.role == "action" and role.lemma == "共有する"
        for role in result.shallow_roles
    )


def test_parse_service_heuristic_detects_tool_object_and_action() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("メールシステムを使って認証資格情報を共有しないでください。")
    )

    role_pairs = {(role.role, role.surface, role.lemma) for role in result.shallow_roles}

    assert ("tool", "メールシステム", "メールシステム") in role_pairs
    assert ("object", "認証資格情報", "認証資格情報") in role_pairs
    assert ("action", "共有しないでください", "共有する") in role_pairs
    assert ("object", "メールシステム", "メールシステム") not in role_pairs


def test_parse_service_heuristic_supports_github_app_and_required_action() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("GitHub App を作成する必要があります。")
    )

    assert any(chunk.surface == "GitHub App" for chunk in result.chunks)
    assert any(
        role.role == "object" and role.surface == "GitHub App"
        for role in result.shallow_roles
    )
    assert any(role.role == "action" and role.lemma == "作成する" for role in result.shallow_roles)
