from semantic_dsl_lab.services.document_parser_service import DocumentParserService


def test_plain_text_document_parser_builds_heading_and_list_blocks() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text=(
            "## ログイン機能\n"
            "- ログイン失敗が5回連続した場合、システムはアカウントをロックする。\n"
            "補足説明。"
        ),
    )

    assert [block.block_type for block in parse_result.blocks] == [
        "heading",
        "list_item",
        "paragraph",
    ]
    assert parse_result.blocks[0].text == "ログイン機能"
    assert parse_result.blocks[1].heading_path == ["ログイン機能"]
    assert parse_result.blocks[2].heading_path == ["ログイン機能"]
    assert parse_result.blocks[1].metadata["marker"] == "-"


def test_markdown_document_parser_builds_table_code_and_note_blocks() -> None:
    parse_result = DocumentParserService().parse(
        source_ref="S1",
        source_text=(
            "## ログイン機能\n"
            "| 項目 | 値 |\n"
            "| --- | --- |\n"
            "| 上限 | 5 |\n"
            "```python\n"
            "print('lock')\n"
            "```\n"
            "> 注意: 管理者は対象外\n"
        ),
    )

    assert [block.block_type for block in parse_result.blocks] == [
        "heading",
        "table",
        "code_block",
        "note",
    ]
    assert parse_result.blocks[1].metadata["has_header"] == "true"
    assert parse_result.blocks[2].metadata["language"] == "python"
    assert parse_result.blocks[3].text == "注意: 管理者は対象外"
