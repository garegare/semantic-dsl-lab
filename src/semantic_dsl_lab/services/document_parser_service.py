import re
from typing import Protocol

from semantic_dsl_lab.models.document_block import (
    DocumentBlock,
    DocumentBlockType,
    DocumentParseResult,
)
from semantic_dsl_lab.models.fragment import Span


class DocumentParser(Protocol):
    """入力を DocumentBlock へ変換する parser。"""

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        """source を block 構造へ正規化する。"""


class PlainTextDocumentParser:
    """plain text を見出し・段落・箇条書きへ分解する parser。"""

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
        """block モデルを組み立てる。"""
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

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        """plain text を block 単位に正規化する。"""
        lines = source_text.splitlines(keepends=True)
        blocks: list[DocumentBlock] = []
        heading_path: list[str] = []
        block_index = 1
        offset = 0
        paragraph_lines: list[tuple[str, int, int]] = []
        list_stack: list[tuple[int, str, str]] = []

        def flush_paragraph() -> None:
            nonlocal block_index
            if not paragraph_lines:
                return
            text = "".join(line for line, _, _ in paragraph_lines).strip()
            if not text:
                paragraph_lines.clear()
                return
            start = paragraph_lines[0][1]
            end = paragraph_lines[-1][2]
            blocks.append(
                self._make_block(
                    block_id=f"B-{block_index:03d}",
                    block_type="paragraph",
                    text=text,
                    source_ref=source_ref,
                    sequence=block_index,
                    span=Span(start=start, end=end),
                    parent_block_id=list_stack[-1][1] if list_stack else None,
                    depth=list_stack[-1][0] + 1 if list_stack else 0,
                    heading_path=list(heading_path),
                )
            )
            block_index += 1
            paragraph_lines.clear()

        for line in lines:
            line_start = offset
            line_end = offset + len(line)
            stripped_line = line.rstrip("\n")
            trimmed = stripped_line.strip()
            offset = line_end

            if not trimmed:
                flush_paragraph()
                list_stack.clear()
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
                continue

            list_match = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", stripped_line)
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
                list_stack.append((depth, block_id, item_text.strip()))
                block_index += 1
                continue

            paragraph_lines.append(
                (
                    stripped_line,
                    line_start,
                    line_end - (1 if line.endswith("\n") else 0),
                )
            )

        flush_paragraph()
        return DocumentParseResult(source_ref=source_ref, blocks=blocks)


class DocumentParserService:
    """入力形式差を吸収して DocumentParseResult を返す service。"""

    def __init__(self, parser: DocumentParser | None = None) -> None:
        """差し替え parser を受けつつ default を plain text にする。"""
        self.parser = parser or PlainTextDocumentParser()

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        """source を parser に流して block 構造へ変換する。"""
        return self.parser.parse(source_ref=source_ref, source_text=source_text)
