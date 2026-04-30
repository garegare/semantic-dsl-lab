from semantic_dsl_lab.models.source_artifact import SourceArtifact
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
        "table_row",
        "table_cell",
        "table_cell",
        "table_row",
        "table_cell",
        "table_cell",
        "code_block",
        "note",
    ]
    assert parse_result.blocks[1].metadata["has_header"] == "true"
    assert parse_result.blocks[2].parent_block_id == "B-002"
    assert parse_result.blocks[3].parent_block_id == "B-002-R01"
    assert parse_result.blocks[5].text == "| 上限 | 5 |"
    assert parse_result.blocks[6].text == "上限"
    assert parse_result.blocks[8].metadata["language"] == "python"
    assert parse_result.blocks[9].text == "注意: 管理者は対象外"


def test_document_parser_service_keeps_artifact_traceability() -> None:
    parse_result = DocumentParserService().parse_artifact(
        SourceArtifact(
            artifact_id="ART-001",
            source_ref="S1",
            format="docx",
            text="## ログイン\n補足説明。",
            path="/tmp/example.docx",
        )
    )

    assert parse_result.source_artifact_id == "ART-001"
    assert parse_result.extracted_document_id == "ED-ART-001"
    assert all(block.source_artifact_id == "ART-001" for block in parse_result.blocks)
    assert all(block.source_element_ids == ["E-001"] for block in parse_result.blocks)
