import zipfile
from pathlib import Path

from semantic_dsl_lab.models.source_artifact import SourceArtifact
from semantic_dsl_lab.services.document_parser_service import DocumentParserService


def _write_minimal_docx(path: Path, document_xml: str) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override
    PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
  />
</Types>""",
        )
        archive.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship
    Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"
  />
</Relationships>""",
        )
        archive.writestr("word/document.xml", document_xml)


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
            format="markdown",
            text="## ログイン\n補足説明。",
        )
    )

    assert parse_result.source_artifact_id == "ART-001"
    assert parse_result.extracted_document_id == "ED-ART-001"
    assert all(block.source_artifact_id == "ART-001" for block in parse_result.blocks)
    assert all(block.source_element_ids == ["E-001"] for block in parse_result.blocks)


def test_docx_artifact_parser_builds_structured_blocks(tmp_path: Path) -> None:
    docx_path = tmp_path / "sample.docx"
    _write_minimal_docx(
        docx_path,
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
      <w:r><w:t>ログイン機能</w:t></w:r>
    </w:p>
    <w:p>
      <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
      <w:r><w:t>ロック条件</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>項目</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>値</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>上限</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>5</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
    <w:p>
      <w:r><w:t>補足説明。</w:t></w:r>
    </w:p>
  </w:body>
</w:document>""",
    )

    parse_result = DocumentParserService().parse_artifact(
        SourceArtifact(
            artifact_id="ART-DOCX-001",
            source_ref="S1",
            format="docx",
            path=str(docx_path),
        )
    )

    assert [block.block_type for block in parse_result.blocks] == [
        "heading",
        "list_item",
        "table",
        "table_row",
        "table_cell",
        "table_cell",
        "table_row",
        "table_cell",
        "table_cell",
        "paragraph",
    ]
    assert parse_result.blocks[0].text == "ログイン機能"
    assert parse_result.blocks[1].heading_path == ["ログイン機能"]
    assert parse_result.blocks[2].metadata["has_header"] == "true"
    assert parse_result.blocks[3].parent_block_id == parse_result.blocks[2].block_id
    assert parse_result.blocks[4].parent_block_id == parse_result.blocks[3].block_id
    assert parse_result.blocks[9].heading_path == ["ログイン機能"]
    assert all(block.source_artifact_id == "ART-DOCX-001" for block in parse_result.blocks)


def test_docx_artifact_parser_uses_final_mode_for_tracked_changes_by_default(
    tmp_path: Path,
) -> None:
    docx_path = tmp_path / "tracked-final.docx"
    _write_minimal_docx(
        docx_path,
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:r><w:t>ログイン</w:t></w:r>
      <w:del><w:r><w:delText>失敗</w:delText></w:r></w:del>
      <w:ins><w:r><w:t>成功</w:t></w:r></w:ins>
    </w:p>
  </w:body>
</w:document>""",
    )

    parse_result = DocumentParserService().parse_artifact(
        SourceArtifact(
            artifact_id="ART-DOCX-TRACK-001",
            source_ref="S1",
            format="docx",
            path=str(docx_path),
        )
    )

    assert parse_result.blocks[0].text == "ログイン成功"
    assert parse_result.blocks[0].metadata["docx_revision_mode"] == "final"
    assert parse_result.blocks[0].metadata["has_insertions"] == "true"
    assert parse_result.blocks[0].metadata["has_deletions"] == "true"


def test_docx_artifact_parser_can_switch_to_original_revision_mode(tmp_path: Path) -> None:
    docx_path = tmp_path / "tracked-original.docx"
    _write_minimal_docx(
        docx_path,
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:r><w:t>ログイン</w:t></w:r>
      <w:del><w:r><w:delText>失敗</w:delText></w:r></w:del>
      <w:ins><w:r><w:t>成功</w:t></w:r></w:ins>
    </w:p>
  </w:body>
</w:document>""",
    )

    parse_result = DocumentParserService().parse_artifact(
        SourceArtifact(
            artifact_id="ART-DOCX-TRACK-002",
            source_ref="S1",
            format="docx",
            path=str(docx_path),
            metadata={"docx_revision_mode": "original"},
        )
    )

    assert parse_result.blocks[0].text == "ログイン失敗"
    assert parse_result.blocks[0].metadata["docx_revision_mode"] == "original"


def test_docx_artifact_parser_preserves_nested_list_parentage(tmp_path: Path) -> None:
    docx_path = tmp_path / "nested-list.docx"
    _write_minimal_docx(
        docx_path,
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
      <w:r><w:t>親項目</w:t></w:r>
    </w:p>
    <w:p>
      <w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr></w:pPr>
      <w:r><w:t>子項目</w:t></w:r>
    </w:p>
    <w:p>
      <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr></w:pPr>
      <w:r><w:t>別リスト</w:t></w:r>
    </w:p>
  </w:body>
</w:document>""",
    )

    parse_result = DocumentParserService().parse_artifact(
        SourceArtifact(
            artifact_id="ART-DOCX-LIST-001",
            source_ref="S1",
            format="docx",
            path=str(docx_path),
        )
    )

    assert [block.block_type for block in parse_result.blocks] == [
        "list_item",
        "list_item",
        "list_item",
    ]
    assert parse_result.blocks[1].parent_block_id == parse_result.blocks[0].block_id
    assert parse_result.blocks[2].parent_block_id is None
    assert parse_result.blocks[0].metadata["num_id"] == "1"
    assert parse_result.blocks[2].metadata["num_id"] == "2"


def test_docx_artifact_parser_does_not_force_first_row_as_header(tmp_path: Path) -> None:
    docx_path = tmp_path / "no-header-table.docx"
    _write_minimal_docx(
        docx_path,
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>2</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>3</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>4</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
  </w:body>
</w:document>""",
    )

    parse_result = DocumentParserService().parse_artifact(
        SourceArtifact(
            artifact_id="ART-DOCX-TABLE-001",
            source_ref="S1",
            format="docx",
            path=str(docx_path),
        )
    )

    assert parse_result.blocks[0].metadata["has_header"] == "false"
    assert parse_result.blocks[0].metadata["header_row_count"] == "0"
    assert parse_result.blocks[1].metadata["row_role"] == "body"
    assert parse_result.blocks[2].metadata["cell_role"] == "body"
