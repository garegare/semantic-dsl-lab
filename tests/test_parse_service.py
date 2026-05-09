import importlib

import pytest

import semantic_dsl_lab.services.parse_service as parse_service_module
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


def _assert_parse_result_shape(result: object) -> None:
    assert hasattr(result, "tokens")
    assert hasattr(result, "chunks")
    assert hasattr(result, "shallow_roles")
    assert isinstance(result.tokens, list)
    assert isinstance(result.chunks, list)
    assert isinstance(result.shallow_roles, list)


def test_parse_service_heuristic_extracts_tokens_and_predicates() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("token を共有しないでください。")
    )

    _assert_parse_result_shape(result)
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
    assert any(
        role.role == "event" and role.lemma == "漏えいする"
        for role in result.shallow_roles
    )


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


@pytest.mark.parametrize(
    ("text", "expected_role", "expected_surface", "expected_lemma"),
    [
        ("リポジトリにプッシュしないでください。", "context", "リポジトリ", "リポジトリ"),
        ("環境変数から読み込む。", "source", "環境変数", "環境変数"),
        ("ログへ記録する。", "destination", "ログ", "ログ"),
        ("管理者として実行する。", "role_context", "管理者", "管理者"),
        ("認証資格情報について記録する。", "context", "認証資格情報", "認証資格情報"),
        ("利用者に対して通知する。", "context", "利用者", "利用者"),
    ],
)
def test_parse_service_heuristic_adds_extended_particle_roles(
    text: str,
    expected_role: str,
    expected_surface: str,
    expected_lemma: str,
) -> None:
    result = ParseService(backend="heuristic").parse(_fragment(text))

    assert any(
        role.role == expected_role
        and role.surface == expected_surface
        and role.lemma == expected_lemma
        for role in result.shallow_roles
    )


def test_parse_service_heuristic_marks_reference_context_neighbor() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("当該ユーザーを承認する。")
    )

    assert any(
        role.role == "context"
        and role.surface == "当該ユーザー"
        and "reference_prefix:当該" in role.evidence
        for role in result.shallow_roles
    )
    assert any(
        role.role == "object" and role.surface == "当該ユーザー"
        for role in result.shallow_roles
    )


def test_parse_service_heuristic_normalizes_except_predicate() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("管理者を除いて通知する。")
    )

    assert any(
        token.surface == "除いて" and token.lemma == "除く" and token.pos == "verb"
        for token in result.tokens
    )


def test_parse_service_heuristic_marks_target_out_result() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("管理者アカウントは対象外とする。")
    )

    assert any(
        role.role == "subject" and role.surface == "管理者アカウント"
        for role in result.shallow_roles
    )
    assert any(
        role.role == "result" and role.surface == "対象外"
        for role in result.shallow_roles
    )


@pytest.mark.parametrize(
    ("text", "tool_surface", "tool_predicate"),
    [
        ("メールシステムを使って認証資格情報を共有しないでください。", "メールシステム", "使う"),
        ("GitHub Actions を使用して認証してください。", "GitHub Actions", "使用する"),
        ("Vault を利用して認証資格情報を保存してください。", "Vault", "利用する"),
        (
            "シークレットスキャンを用いて資格情報を検査してください。",
            "シークレットスキャン",
            "用いる",
        ),
    ],
)
def test_parse_service_heuristic_treats_tool_predicates_as_tool_context(
    text: str,
    tool_surface: str,
    tool_predicate: str,
) -> None:
    result = ParseService(backend="heuristic").parse(_fragment(text))

    role_pairs = {(role.role, role.surface, role.lemma) for role in result.shallow_roles}

    assert ("tool", tool_surface, tool_surface) in role_pairs
    assert ("object", tool_surface, tool_surface) not in role_pairs
    assert any(
        role.role == "action" and role.lemma == tool_predicate
        for role in result.shallow_roles
    )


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


@pytest.mark.parametrize(
    ("text", "expected_surface"),
    [
        ("GitHub Actions シークレットまたを保護してください。", "GitHub Actions シークレット"),
        ("シークレットまたを保護してください。", "シークレット"),
    ],
)
def test_parse_service_heuristic_stops_chunks_at_discourse_markers(
    text: str,
    expected_surface: str,
) -> None:
    result = ParseService(backend="heuristic").parse(_fragment(text))

    chunk_surfaces = {chunk.surface for chunk in result.chunks}

    assert expected_surface in chunk_surfaces
    assert all("また" not in chunk_surface for chunk_surface in chunk_surfaces)


@pytest.mark.parametrize(
    ("text", "expected_lemma"),
    [
        ("作成する必要があります。", "作成する"),
        ("使用することを検討してください。", "使用する"),
        ("認証する必要があります。", "認証する"),
        ("暗号化してください。", "暗号化する"),
        ("プッシュしないでください。", "プッシュする"),
        ("ハードコーディングしないでください。", "ハードコーディングする"),
    ],
)
def test_parse_service_heuristic_normalizes_general_and_technical_predicates(
    text: str,
    expected_lemma: str,
) -> None:
    result = ParseService(backend="heuristic").parse(_fragment(text))

    predicate_tokens = [token for token in result.tokens if token.pos == "verb"]

    assert predicate_tokens
    assert predicate_tokens[0].lemma == expected_lemma


def test_parse_service_heuristic_marks_stopword_reference_and_obligation_features() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("これらの詳細をご覧ください。必ず暗号化してください。")
    )

    token_map = {token.surface: token for token in result.tokens if token.surface != "。"}

    assert token_map["これら"].is_stopword
    assert "discourse_marker" in token_map["これら"].features
    assert "reference_pronoun" in token_map["これら"].features
    assert token_map["詳細"].is_stopword
    assert "reference_marker" in token_map["詳細"].features
    assert token_map["ご覧ください"].is_stopword
    assert "sentence_end_function" in token_map["ご覧ください"].features
    obligation_predicates = [
        token
        for token in result.tokens
        if token.pos == "verb" and "obligation_signal" in token.features
    ]
    assert obligation_predicates
    assert obligation_predicates[0].lemma == "暗号化する"


def test_parse_service_heuristic_detects_code_and_file_tokens() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment(
            ".env ファイルに GITHUB_TOKEN を保存し、"
            "GitHub App と GitHub Actions で secret scanning を実行する。"
        )
    )

    token_map = {token.surface: token for token in result.tokens}
    chunk_map = {chunk.surface: chunk for chunk in result.chunks}

    assert "file_token" in token_map[".env"].features
    assert "constant_token" in token_map["GITHUB_TOKEN"].features
    assert ".env ファイル" in chunk_map
    assert chunk_map[".env ファイル"].chunk_type == "noun_chunk"
    assert "GitHub App" in chunk_map
    assert "GitHub Actions" in chunk_map
    assert "secret scanning" in chunk_map


def test_parse_service_heuristic_keeps_dot_prefix_in_env_file_chunks() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("認証資格情報を .env ファイルに保管してください。")
    )

    token_map = {token.surface: token for token in result.tokens}
    chunk_map = {chunk.surface: chunk for chunk in result.chunks}

    assert ".env" in token_map
    assert token_map[".env"].lemma == ".env"
    assert ".env ファイル" in chunk_map
    assert chunk_map[".env ファイル"].lemma == ".env ファイル"


@pytest.mark.parametrize(
    ("text", "expected_surface", "expected_lemma"),
    [
        ("認証資格情報を .env ファイルに保管してください。", "保管してください", "保管する"),
        ("認証資格情報を .env ファイルに保管できます。", "保管できます", "保管する"),
        ("認証資格情報を .env ファイルに保管できる。", "保管できる", "保管する"),
        ("認証資格情報を .env ファイルに保存できます。", "保存できます", "保存する"),
        ("認証資格情報を .env ファイルに格納できる。", "格納できる", "格納する"),
        (
            "認証資格情報を .env ファイルに保管する必要があります。",
            "保管する必要があります",
            "保管する",
        ),
    ],
)
def test_parse_service_heuristic_normalizes_hokan_only_when_suffix_attaches(
    text: str,
    expected_surface: str,
    expected_lemma: str,
) -> None:
    result = ParseService(backend="heuristic").parse(_fragment(text))

    assert any(
        token.surface == expected_surface and token.pos == "verb" and token.lemma == expected_lemma
        for token in result.tokens
    )


def test_parse_service_heuristic_keeps_hokan_standalone_as_noun() -> None:
    result = ParseService(backend="heuristic").parse(_fragment("保管 の手順を参照してください。"))

    assert any(
        token.surface == "保管" and token.pos == "noun" and token.lemma == "保管"
        for token in result.tokens
    )


def test_parse_service_heuristic_excludes_url_path_chunks() -> None:
    result = ParseService(backend="heuristic").parse(
        _fragment("詳細は /actions/security-guides/encrypted-secrets を参照してください。")
    )

    assert any("url_derived" in token.features for token in result.tokens)
    assert all(
        "/actions/security-guides/encrypted-secrets" != chunk.surface for chunk in result.chunks
    )


def test_parse_service_auto_falls_back_to_heuristic_with_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_import_module(name: str) -> object:
        if name == "sudachipy":
            raise ModuleNotFoundError(name)
        return importlib.import_module(name)

    monkeypatch.setattr(parse_service_module, "import_module", fake_import_module)

    result = ParseService(backend="auto").parse(
        _fragment("認証資格情報を共有しないでください。")
    )

    _assert_parse_result_shape(result)
    assert result.backend == "heuristic"
    assert result.chunks
    assert result.shallow_roles


def test_parse_service_backend_shapes_match_without_sudachi() -> None:
    heuristic_result = ParseService(backend="heuristic").parse(
        _fragment("認証資格情報を共有しないでください。")
    )
    auto_result = ParseService(backend="auto").parse(
        _fragment("認証資格情報を共有しないでください。")
    )

    for result in (heuristic_result, auto_result):
        _assert_parse_result_shape(result)
        assert result.chunks
        assert result.shallow_roles

    assert set(type(heuristic_result).model_fields) == set(type(auto_result).model_fields)


def test_parse_service_sudachi_backend_enriches_shape_when_available() -> None:
    pytest.importorskip("sudachipy")
    pytest.importorskip("sudachidict_core")

    result = ParseService(backend="sudachi").parse(
        _fragment("認証資格情報を共有しないでください。")
    )

    _assert_parse_result_shape(result)
    assert result.backend == "sudachi"
    assert result.tokens
    assert result.chunks
    assert any(chunk.chunk_type == "predicate" for chunk in result.chunks)
    assert any(chunk.chunk_type == "noun_chunk" for chunk in result.chunks)
    assert result.shallow_roles


def test_parse_service_backend_shapes_match_with_sudachi_when_available() -> None:
    pytest.importorskip("sudachipy")
    pytest.importorskip("sudachidict_core")

    heuristic_result = ParseService(backend="heuristic").parse(
        _fragment("認証資格情報を共有しないでください。")
    )
    sudachi_result = ParseService(backend="sudachi").parse(
        _fragment("認証資格情報を共有しないでください。")
    )

    assert set(type(heuristic_result).model_fields) == set(type(sudachi_result).model_fields)
    _assert_parse_result_shape(sudachi_result)
