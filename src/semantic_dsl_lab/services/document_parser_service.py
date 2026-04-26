import re
from typing import Protocol

from semantic_dsl_lab.models.document_block import (
    DocumentBlock,
    DocumentBlockType,
    DocumentParseResult,
)
from semantic_dsl_lab.models.fragment import Span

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
    ) -> DocumentBlock:
        """table lines を table block へ正規化する。"""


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
            metadata=metadata or {},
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
    ) -> DocumentBlock:
        normalized_lines = [line.strip() for line, _, _ in lines]
        has_header = (
            len(normalized_lines) >= 2
            and self.SEPARATOR_PATTERN.match(normalized_lines[1]) is not None
        )
        header_line = normalized_lines[0]
        column_count = len(
            [cell for cell in header_line.strip("|").split("|") if cell.strip()]
        )
        span = Span(start=lines[0][1], end=lines[-1][2])
        return BaseDocumentParser._make_block(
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
                "row_count": str(len(normalized_lines) - (2 if has_header else 0)),
            },
        )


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
                blocks.append(
                    self.table_parser.parse(
                        source_ref=source_ref,
                        block_id=f"B-{block_index:03d}",
                        sequence=block_index,
                        heading_path=list(heading_path),
                        lines=table_lines,
                    )
                )
                block_index += 1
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


class DocumentParserService:
    """入力形式差を吸収して DocumentParseResult を返す service。"""

    def __init__(self, parser: DocumentParser | None = None) -> None:
        self.parser = parser or MarkdownDocumentParser()

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        return self.parser.parse(source_ref=source_ref, source_text=source_text)
