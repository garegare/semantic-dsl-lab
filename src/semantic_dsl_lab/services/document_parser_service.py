import re
from typing import Protocol

from semantic_dsl_lab.models.document_block import (
    DocumentBlock,
    DocumentBlockType,
    DocumentParseResult,
)
from semantic_dsl_lab.models.extracted_document import (
    ExtractedDocument,
    ExtractedElement,
    ExtractionProvenance,
)
from semantic_dsl_lab.models.fragment import Span
from semantic_dsl_lab.models.source_artifact import SourceArtifact

LineWithSpan = tuple[str, int, int]


class DocumentParser(Protocol):
    """入力を DocumentBlock へ変換する parser。"""

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        """source を block 構造へ正規化する。"""


class TableParser(Protocol):
    """table block の差し替え口。"""

    def parse(
        self,
        source_ref: str,
        block_id: str,
        sequence: int,
        heading_path: list[str],
        lines: list[LineWithSpan],
    ) -> list[DocumentBlock]:
        """table lines を table 系 block 群へ正規化する。"""


class SourceExtractor(Protocol):
    """artifact を入力依存の抽出表現へ変換する。"""

    def extract(self, source_artifact: SourceArtifact) -> ExtractedDocument:
        """artifact から抽出結果を返す。"""


class ExtractedDocumentCanonicalizer(Protocol):
    """抽出表現を canonical DocumentBlock へ正規化する。"""

    def canonicalize(self, extracted_document: ExtractedDocument) -> DocumentParseResult:
        """抽出結果から canonical block を返す。"""


class BaseDocumentParser:
    """共通 block 組み立てを持つ基底 parser。"""

    @staticmethod
    def _make_block(
        block_id: str,
        block_type: DocumentBlockType,
        text: str,
        source_ref: str,
        sequence: int,
        span: Span | None,
        parent_block_id: str | None,
        depth: int,
        heading_path: list[str],
        source_artifact_id: str | None = None,
        source_element_ids: list[str] | None = None,
        metadata: dict[str, str] | None = None,
    ) -> DocumentBlock:
        return DocumentBlock(
            block_id=block_id,
            block_type=block_type,
            text=text,
            source_ref=source_ref,
            sequence=sequence,
            span=span,
            parent_block_id=parent_block_id,
            depth=depth,
            heading_path=heading_path,
            source_artifact_id=source_artifact_id,
            source_element_ids=list(source_element_ids or []),
            metadata=metadata or {},
        )


class TextSourceExtractor:
    """text 系 artifact を最小の抽出表現へ変換する extractor。"""

    def extract(self, source_artifact: SourceArtifact) -> ExtractedDocument:
        return ExtractedDocument(
            extracted_document_id=f"ED-{source_artifact.artifact_id}",
            source_ref=source_artifact.source_ref,
            artifact_id=source_artifact.artifact_id,
            elements=[
                ExtractedElement(
                    element_id="E-001",
                    element_type="raw_text",
                    text=source_artifact.text,
                    metadata={
                        "format": source_artifact.format,
                        **source_artifact.metadata,
                    },
                    provenance=ExtractionProvenance(
                        artifact_id=source_artifact.artifact_id,
                        span=Span(start=0, end=len(source_artifact.text)),
                        extraction_method="text_passthrough",
                    ),
                )
            ],
            metadata={"format": source_artifact.format},
        )


class MarkdownTableParser:
    """Markdown pipe table を 1 block にまとめる parser。"""

    SEPARATOR_PATTERN = re.compile(r"^\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?$")

    def parse(
        self,
        source_ref: str,
        block_id: str,
        sequence: int,
        heading_path: list[str],
        lines: list[LineWithSpan],
    ) -> list[DocumentBlock]:
        normalized_lines = [line.strip() for line, _, _ in lines]
        has_header = (
            len(normalized_lines) >= 2
            and self.SEPARATOR_PATTERN.match(normalized_lines[1]) is not None
        )
        row_lines = normalized_lines[:1] + normalized_lines[2:] if has_header else normalized_lines
        row_spans = lines[:1] + lines[2:] if has_header else lines
        column_count = max(
            (
                len([cell for cell in line.strip("|").split("|")])
                for line in row_lines
            ),
            default=0,
        )
        span = Span(start=lines[0][1], end=lines[-1][2])
        blocks = [
            BaseDocumentParser._make_block(
                block_id=block_id,
                block_type="table",
                text="\n".join(normalized_lines),
                source_ref=source_ref,
                sequence=sequence,
                span=span,
                parent_block_id=None,
                depth=0,
                heading_path=heading_path,
                metadata={
                    "has_header": str(has_header).lower(),
                    "column_count": str(column_count),
                    "row_count": str(max(len(row_lines) - (1 if has_header else 0), 0)),
                },
            )
        ]
        next_sequence = sequence + 1

        for row_index, ((_row_text, row_start, row_end), normalized_row) in enumerate(
            zip(row_spans, row_lines, strict=False),
            start=1,
        ):
            row_cells = [cell.strip() for cell in normalized_row.strip("|").split("|")]
            row_role = "header" if has_header and row_index == 1 else "body"
            row_block_id = f"{block_id}-R{row_index:02d}"
            blocks.append(
                BaseDocumentParser._make_block(
                    block_id=row_block_id,
                    block_type="table_row",
                    text=normalized_row,
                    source_ref=source_ref,
                    sequence=next_sequence,
                    span=Span(start=row_start, end=row_end),
                    parent_block_id=block_id,
                    depth=1,
                    heading_path=heading_path,
                    metadata={
                        "row_index": str(row_index),
                        "row_role": row_role,
                    },
                )
            )
            next_sequence += 1
            for column_index, cell_text in enumerate(row_cells, start=1):
                cell_block_id = f"{row_block_id}-C{column_index:02d}"
                blocks.append(
                    BaseDocumentParser._make_block(
                        block_id=cell_block_id,
                        block_type="table_cell",
                        text=cell_text,
                        source_ref=source_ref,
                        sequence=next_sequence,
                        span=Span(start=row_start, end=row_end),
                        parent_block_id=row_block_id,
                        depth=2,
                        heading_path=heading_path,
                        metadata={
                            "row_index": str(row_index),
                            "column_index": str(column_index),
                            "cell_role": row_role,
                            "table_block_id": block_id,
                        },
                    )
                )
                next_sequence += 1

        return blocks


class MarkdownDocumentParser(BaseDocumentParser):
    """Markdown を heading/list/code/table/note/paragraph に分解する parser。"""

    def __init__(self, table_parser: TableParser | None = None) -> None:
        self.table_parser = table_parser or MarkdownTableParser()

    @staticmethod
    def _is_pipe_table_line(trimmed: str) -> bool:
        return trimmed.startswith("|") and "|" in trimmed[1:]

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        lines = source_text.splitlines(keepends=True)
        blocks: list[DocumentBlock] = []
        heading_path: list[str] = []
        list_stack: list[tuple[int, str]] = []
        paragraph_lines: list[LineWithSpan] = []
        block_index = 1
        offset = 0
        line_index = 0

        def flush_paragraph() -> None:
            nonlocal block_index
            if not paragraph_lines:
                return
            text = "".join(line for line, _, _ in paragraph_lines).strip()
            if not text:
                paragraph_lines.clear()
                return
            blocks.append(
                self._make_block(
                    block_id=f"B-{block_index:03d}",
                    block_type="paragraph",
                    text=text,
                    source_ref=source_ref,
                    sequence=block_index,
                    span=Span(
                        start=paragraph_lines[0][1],
                        end=paragraph_lines[-1][2],
                    ),
                    parent_block_id=list_stack[-1][1] if list_stack else None,
                    depth=list_stack[-1][0] + 1 if list_stack else 0,
                    heading_path=list(heading_path),
                )
            )
            block_index += 1
            paragraph_lines.clear()

        while line_index < len(lines):
            line = lines[line_index]
            line_start = offset
            line_end = offset + len(line)
            offset = line_end
            stripped_line = line.rstrip("\n")
            trimmed = stripped_line.strip()

            if not trimmed:
                flush_paragraph()
                list_stack.clear()
                line_index += 1
                continue

            code_match = re.match(r"^(```+)\s*(\S+)?\s*$", trimmed)
            if code_match is not None:
                flush_paragraph()
                list_stack.clear()
                fence, language = code_match.groups()
                code_lines: list[LineWithSpan] = []
                code_start = line_start
                code_end = line_end - (1 if line.endswith("\n") else 0)
                line_index += 1
                while line_index < len(lines):
                    inner_line = lines[line_index]
                    inner_start = offset
                    inner_end = offset + len(inner_line)
                    offset = inner_end
                    inner_stripped = inner_line.rstrip("\n")
                    inner_trimmed = inner_stripped.strip()
                    if re.match(rf"^{re.escape(fence)}\s*$", inner_trimmed):
                        code_end = inner_end - (1 if inner_line.endswith("\n") else 0)
                        break
                    code_lines.append(
                        (
                            inner_stripped,
                            inner_start,
                            inner_end - (1 if inner_line.endswith("\n") else 0),
                        )
                    )
                    code_end = inner_end - (1 if inner_line.endswith("\n") else 0)
                    line_index += 1
                blocks.append(
                    self._make_block(
                        block_id=f"B-{block_index:03d}",
                        block_type="code_block",
                        text="\n".join(line for line, _, _ in code_lines),
                        source_ref=source_ref,
                        sequence=block_index,
                        span=Span(start=code_start, end=code_end),
                        parent_block_id=None,
                        depth=0,
                        heading_path=list(heading_path),
                        metadata={"language": language or ""},
                    )
                )
                block_index += 1
                line_index += 1
                continue

            heading_match = re.match(r"^(#{1,6})\s+(.*)$", trimmed)
            if heading_match is not None:
                flush_paragraph()
                hashes, heading_text = heading_match.groups()
                depth = len(hashes)
                heading_path = heading_path[: depth - 1] + [heading_text]
                blocks.append(
                    self._make_block(
                        block_id=f"B-{block_index:03d}",
                        block_type="heading",
                        text=heading_text,
                        source_ref=source_ref,
                        sequence=block_index,
                        span=Span(
                            start=line_start,
                            end=line_end - (1 if line.endswith("\n") else 0),
                        ),
                        parent_block_id=None,
                        depth=depth,
                        heading_path=list(heading_path),
                        metadata={"marker": hashes},
                    )
                )
                block_index += 1
                list_stack.clear()
                line_index += 1
                continue

            if self._is_pipe_table_line(trimmed):
                flush_paragraph()
                list_stack.clear()
                table_lines: list[LineWithSpan] = [
                    (trimmed, line_start, line_end - (1 if line.endswith("\n") else 0))
                ]
                line_index += 1
                while line_index < len(lines):
                    table_line = lines[line_index]
                    table_start = offset
                    table_end = offset + len(table_line)
                    table_trimmed = table_line.rstrip("\n").strip()
                    if not table_trimmed or not self._is_pipe_table_line(table_trimmed):
                        break
                    offset = table_end
                    table_lines.append(
                        (
                            table_trimmed,
                            table_start,
                            table_end - (1 if table_line.endswith("\n") else 0),
                        )
                    )
                    line_index += 1
                table_blocks = self.table_parser.parse(
                    source_ref=source_ref,
                    block_id=f"B-{block_index:03d}",
                    sequence=block_index,
                    heading_path=list(heading_path),
                    lines=table_lines,
                )
                blocks.extend(table_blocks)
                block_index += len(table_blocks)
                continue

            note_match = re.match(r"^>\s?(.*)$", stripped_line)
            if note_match is not None:
                flush_paragraph()
                list_stack.clear()
                note_lines: list[LineWithSpan] = [
                    (
                        note_match.group(1).strip(),
                        line_start,
                        line_end - (1 if line.endswith("\n") else 0),
                    )
                ]
                line_index += 1
                while line_index < len(lines):
                    note_line = lines[line_index]
                    note_start = offset
                    note_end = offset + len(note_line)
                    note_match = re.match(r"^>\s?(.*)$", note_line.rstrip("\n"))
                    if note_match is None:
                        break
                    offset = note_end
                    note_lines.append(
                        (
                            note_match.group(1).strip(),
                            note_start,
                            note_end - (1 if note_line.endswith("\n") else 0),
                        )
                    )
                    line_index += 1
                blocks.append(
                    self._make_block(
                        block_id=f"B-{block_index:03d}",
                        block_type="note",
                        text="\n".join(line for line, _, _ in note_lines).strip(),
                        source_ref=source_ref,
                        sequence=block_index,
                        span=Span(start=note_lines[0][1], end=note_lines[-1][2]),
                        parent_block_id=None,
                        depth=0,
                        heading_path=list(heading_path),
                        metadata={"marker": ">"},
                    )
                )
                block_index += 1
                continue

            list_match = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", stripped_line)
            if list_match is not None:
                flush_paragraph()
                indent, marker, item_text = list_match.groups()
                depth = len(indent) // 2
                while list_stack and list_stack[-1][0] >= depth:
                    list_stack.pop()
                parent_block_id = list_stack[-1][1] if list_stack else None
                block_id = f"B-{block_index:03d}"
                blocks.append(
                    self._make_block(
                        block_id=block_id,
                        block_type="list_item",
                        text=item_text.strip(),
                        source_ref=source_ref,
                        sequence=block_index,
                        span=Span(
                            start=line_start,
                            end=line_end - (1 if line.endswith("\n") else 0),
                        ),
                        parent_block_id=parent_block_id,
                        depth=depth,
                        heading_path=list(heading_path),
                        metadata={"marker": marker},
                    )
                )
                list_stack.append((depth, block_id))
                block_index += 1
                line_index += 1
                continue

            paragraph_lines.append(
                (
                    stripped_line,
                    line_start,
                    line_end - (1 if line.endswith("\n") else 0),
                )
            )
            line_index += 1

        flush_paragraph()
        return DocumentParseResult(source_ref=source_ref, blocks=blocks)


class PlainTextDocumentParser(MarkdownDocumentParser):
    """plain text 後方互換名。"""


class MarkdownExtractedDocumentCanonicalizer:
    """text 系 extracted document を既存 Markdown parser で canonical 化する。"""

    def __init__(self, parser: DocumentParser | None = None) -> None:
        self.parser = parser or MarkdownDocumentParser()

    def canonicalize(self, extracted_document: ExtractedDocument) -> DocumentParseResult:
        raw_text_elements = [
            element for element in extracted_document.elements if element.element_type == "raw_text"
        ]
        source_text = "\n".join(element.text for element in raw_text_elements)
        parse_result = self.parser.parse(
            source_ref=extracted_document.source_ref,
            source_text=source_text,
        )
        source_element_ids = [element.element_id for element in raw_text_elements]
        for block in parse_result.blocks:
            block.source_artifact_id = extracted_document.artifact_id
            block.source_element_ids = list(source_element_ids)
        parse_result.source_artifact_id = extracted_document.artifact_id
        parse_result.extracted_document_id = extracted_document.extracted_document_id
        return parse_result


class DocumentParserService:
    """入力形式差を吸収して canonical DocumentParseResult を返す service。"""

    def __init__(
        self,
        parser: DocumentParser | None = None,
        extractor: SourceExtractor | None = None,
        canonicalizer: ExtractedDocumentCanonicalizer | None = None,
    ) -> None:
        default_parser = parser or MarkdownDocumentParser()
        self.parser = default_parser
        self.extractor = extractor or TextSourceExtractor()
        self.canonicalizer = canonicalizer or MarkdownExtractedDocumentCanonicalizer(
            parser=default_parser
        )

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        return self.parse_artifact(
            SourceArtifact(
                artifact_id=source_ref,
                source_ref=source_ref,
                format="markdown",
                text=source_text,
            )
        )

    def parse_artifact(self, source_artifact: SourceArtifact) -> DocumentParseResult:
        extracted_document = self.extractor.extract(source_artifact)
        return self.canonicalizer.canonicalize(extracted_document)
