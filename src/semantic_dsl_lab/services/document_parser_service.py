import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from xml.etree import ElementTree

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
DOCX_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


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


@dataclass(frozen=True)
class ArtifactRoute:
    """format ごとの extraction/canonicalization route。"""

    extractor: SourceExtractor
    canonicalizer: ExtractedDocumentCanonicalizer


class ArtifactRouteRegistry:
    """artifact format ごとの route registry。"""

    def __init__(self, default_route: ArtifactRoute) -> None:
        self.default_route = default_route
        self.routes: dict[str, ArtifactRoute] = {}

    def register(self, source_format: str, route: ArtifactRoute) -> None:
        self.routes[source_format] = route

    def resolve(self, source_format: str) -> ArtifactRoute:
        return self.routes.get(source_format, self.default_route)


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


class DocxSourceExtractor:
    """minimal `.docx` OOXML extractor."""

    def __init__(self, revision_mode: str = "final") -> None:
        self.revision_mode = revision_mode

    def extract(self, source_artifact: SourceArtifact) -> ExtractedDocument:
        if source_artifact.path is None:
            raise ValueError("docx artifact requires path")
        revision_mode = source_artifact.metadata.get("docx_revision_mode", self.revision_mode)
        if revision_mode not in {"final", "original"}:
            raise ValueError("docx_revision_mode must be 'final' or 'original'")
        document_xml = self._read_document_xml(Path(source_artifact.path))
        root = ElementTree.fromstring(document_xml)
        parent_map = self._build_parent_map(root)
        body = root.find("w:body", DOCX_NS)
        if body is None:
            return ExtractedDocument(
                extracted_document_id=f"ED-{source_artifact.artifact_id}",
                source_ref=source_artifact.source_ref,
                artifact_id=source_artifact.artifact_id,
                metadata={"format": source_artifact.format},
            )

        elements: list[ExtractedElement] = []
        heading_path: list[str] = []
        paragraph_index = 0
        table_index = 0
        list_stack: dict[int, str] = {}
        active_list_num_id: str | None = None
        element_index = 1
        tracked_changes_detected = False

        for child in body:
            tag = self._local_name(child.tag)
            if tag == "p":
                paragraph_index += 1
                text, revision_flags = self._paragraph_text(child, revision_mode, parent_map)
                tracked_changes_detected = tracked_changes_detected or any(revision_flags.values())
                style_id = self._paragraph_style_id(child)
                list_info = self._list_info(child, style_id)
                if not text.strip():
                    continue
                element_id = f"E-{element_index:03d}"
                element_index += 1
                if style_id.startswith("Heading"):
                    heading_level = self._heading_level(style_id)
                    heading_path = heading_path[: heading_level - 1] + [text.strip()]
                    list_stack.clear()
                    elements.append(
                        ExtractedElement(
                            element_id=element_id,
                            element_type="heading",
                            text=text.strip(),
                            heading_path=list(heading_path),
                            depth=heading_level,
                            metadata={
                                "style_id": style_id,
                                **self._revision_metadata(revision_flags, revision_mode),
                            },
                            provenance=ExtractionProvenance(
                                artifact_id=source_artifact.artifact_id,
                                extraction_method="docx_xml",
                                evidence_refs=[f"word/document.xml:p[{paragraph_index}]"],
                            ),
                        )
                    )
                    continue

                if list_info is not None:
                    list_level, list_num_id = list_info
                    if (
                        list_level == 0
                        and list_num_id is not None
                        and active_list_num_id != list_num_id
                    ):
                        list_stack.clear()
                    active_list_num_id = list_num_id
                    parent_element_id = list_stack.get(list_level - 1)
                    list_stack = {
                        level: existing_id
                        for level, existing_id in list_stack.items()
                        if level < list_level
                    }
                    list_stack[list_level] = element_id
                    elements.append(
                        ExtractedElement(
                            element_id=element_id,
                            element_type="list_item",
                            text=text.strip(),
                            parent_element_id=parent_element_id,
                            heading_path=list(heading_path),
                            depth=list_level,
                            metadata={
                                "style_id": style_id,
                                "list_level": str(list_level),
                                "num_id": list_num_id or "",
                                "marker": self._list_marker(child),
                                **self._revision_metadata(revision_flags, revision_mode),
                            },
                            provenance=ExtractionProvenance(
                                artifact_id=source_artifact.artifact_id,
                                extraction_method="docx_xml",
                                evidence_refs=[f"word/document.xml:p[{paragraph_index}]"],
                            ),
                        )
                    )
                    continue

                list_stack.clear()
                active_list_num_id = None
                elements.append(
                    ExtractedElement(
                        element_id=element_id,
                        element_type="paragraph",
                        text=text.strip(),
                        heading_path=list(heading_path),
                        metadata={
                            "style_id": style_id,
                            **self._revision_metadata(revision_flags, revision_mode),
                        },
                        provenance=ExtractionProvenance(
                            artifact_id=source_artifact.artifact_id,
                            extraction_method="docx_xml",
                            evidence_refs=[f"word/document.xml:p[{paragraph_index}]"],
                        ),
                    )
                )
                continue

            if tag != "tbl":
                continue

            list_stack.clear()
            active_list_num_id = None
            table_index += 1
            table_element_id = f"E-{element_index:03d}"
            element_index += 1
            ordered_child_elements: list[ExtractedElement] = []
            row_entries: list[tuple[ExtractedElement, list[ExtractedElement]]] = []
            row_texts: list[str] = []
            max_columns = 0

            for row_index, row in enumerate(child.findall("w:tr", DOCX_NS), start=1):
                row_element_id = f"E-{element_index:03d}"
                element_index += 1
                row_cells: list[str] = []
                row_cell_elements: list[ExtractedElement] = []
                row_has_insertions = False
                row_has_deletions = False
                for column_index, cell in enumerate(row.findall("w:tc", DOCX_NS), start=1):
                    cell_text, revision_flags = self._table_cell_text(
                        cell,
                        revision_mode,
                        parent_map,
                    )
                    tracked_changes_detected = (
                        tracked_changes_detected or any(revision_flags.values())
                    )
                    row_has_insertions = row_has_insertions or revision_flags["has_insertions"]
                    row_has_deletions = row_has_deletions or revision_flags["has_deletions"]
                    row_cells.append(cell_text)
                    row_cell_elements.append(
                        ExtractedElement(
                            element_id=f"E-{element_index:03d}",
                            element_type="table_cell",
                            text=cell_text,
                            parent_element_id=row_element_id,
                            heading_path=list(heading_path),
                            depth=2,
                            metadata={
                                "row_index": str(row_index),
                                "column_index": str(column_index),
                                "cell_role": "body",
                                "table_element_id": table_element_id,
                                **self._revision_metadata(revision_flags, revision_mode),
                            },
                            provenance=ExtractionProvenance(
                                artifact_id=source_artifact.artifact_id,
                                extraction_method="docx_xml",
                                evidence_refs=[
                                    f"word/document.xml:tbl[{table_index}]/tr[{row_index}]/tc[{column_index}]"
                                ],
                            ),
                        )
                    )
                    element_index += 1
                max_columns = max(max_columns, len(row_cells))
                row_text = " | ".join(row_cells)
                row_texts.append(row_text)
                row_element = ExtractedElement(
                    element_id=row_element_id,
                    element_type="table_row",
                    text=row_text,
                    parent_element_id=table_element_id,
                    children_ids=[cell.element_id for cell in row_cell_elements],
                    heading_path=list(heading_path),
                    depth=1,
                    metadata={
                        "row_index": str(row_index),
                        "row_role": "body",
                        **self._revision_metadata(
                            {
                                "has_insertions": row_has_insertions,
                                "has_deletions": row_has_deletions,
                            },
                            revision_mode,
                        ),
                    },
                    provenance=ExtractionProvenance(
                        artifact_id=source_artifact.artifact_id,
                        extraction_method="docx_xml",
                        evidence_refs=[f"word/document.xml:tbl[{table_index}]/tr[{row_index}]"],
                    ),
                )
                row_entries.append((row_element, row_cell_elements))

            header_row_count = self._header_row_count(child, row_entries)
            ordered_child_elements = []
            for row_position, (row_element, row_cell_elements) in enumerate(row_entries, start=1):
                row_role = "header" if row_position <= header_row_count else "body"
                row_element.metadata["row_role"] = row_role
                for cell_element in row_cell_elements:
                    cell_element.metadata["cell_role"] = row_role
                ordered_child_elements.append(row_element)
                ordered_child_elements.extend(row_cell_elements)

            elements.append(
                ExtractedElement(
                    element_id=table_element_id,
                    element_type="table",
                    text="\n".join(row_texts),
                    children_ids=[
                        child_element.element_id
                        for child_element in ordered_child_elements
                        if child_element.element_type == "table_row"
                    ],
                    heading_path=list(heading_path),
                    metadata={
                        "has_header": str(header_row_count > 0).lower(),
                        "header_row_count": str(header_row_count),
                        "row_count": str(
                            len(
                                [
                                    child_element
                                    for child_element in ordered_child_elements
                                    if child_element.element_type == "table_row"
                                ]
                            )
                        ),
                        "column_count": str(max_columns),
                        "docx_revision_mode": revision_mode,
                    },
                    provenance=ExtractionProvenance(
                        artifact_id=source_artifact.artifact_id,
                        extraction_method="docx_xml",
                        evidence_refs=[f"word/document.xml:tbl[{table_index}]"],
                    ),
                )
            )
            elements.extend(ordered_child_elements)

        return ExtractedDocument(
            extracted_document_id=f"ED-{source_artifact.artifact_id}",
            source_ref=source_artifact.source_ref,
            artifact_id=source_artifact.artifact_id,
            elements=elements,
            metadata={
                "format": source_artifact.format,
                "docx_revision_mode": revision_mode,
                "tracked_changes_detected": str(tracked_changes_detected).lower(),
            },
        )

    @staticmethod
    def _read_document_xml(path: Path) -> bytes:
        with zipfile.ZipFile(path) as archive:
            return archive.read("word/document.xml")

    @staticmethod
    def _local_name(tag: str) -> str:
        return tag.rsplit("}", maxsplit=1)[-1]

    @staticmethod
    def _paragraph_text(
        paragraph: ElementTree.Element,
        revision_mode: str,
        parent_map: dict[int, ElementTree.Element],
    ) -> tuple[str, dict[str, bool]]:
        texts: list[str] = []
        has_insertions = False
        has_deletions = False
        for node in paragraph.iter():
            local_name = DocxSourceExtractor._local_name(node.tag)
            if local_name == "ins":
                has_insertions = True
                continue
            if local_name == "del":
                has_deletions = True
                continue
            if local_name == "t" and node.text and DocxSourceExtractor._should_include_text_node(
                node,
                revision_mode,
                parent_map,
            ):
                texts.append(node.text)
            elif (
                local_name == "delText"
                and node.text
                and DocxSourceExtractor._should_include_deleted_text(
                    node,
                    revision_mode,
                    parent_map,
                )
            ):
                texts.append(node.text)
            elif local_name == "tab":
                texts.append("\t")
            elif local_name == "br":
                texts.append("\n")
        return "".join(texts), {
            "has_insertions": has_insertions,
            "has_deletions": has_deletions,
        }

    @staticmethod
    def _paragraph_style_id(paragraph: ElementTree.Element) -> str:
        style = paragraph.find("w:pPr/w:pStyle", DOCX_NS)
        if style is None:
            return ""
        return style.attrib.get(f"{{{DOCX_NS['w']}}}val", "")

    @staticmethod
    def _heading_level(style_id: str) -> int:
        match = re.search(r"(\d+)$", style_id)
        if match is None:
            return 1
        return max(1, int(match.group(1)))

    @staticmethod
    def _list_info(
        paragraph: ElementTree.Element,
        style_id: str,
    ) -> tuple[int, str | None] | None:
        level = paragraph.find("w:pPr/w:numPr/w:ilvl", DOCX_NS)
        num_id = paragraph.find("w:pPr/w:numPr/w:numId", DOCX_NS)
        if level is not None:
            raw_level = level.attrib.get(f"{{{DOCX_NS['w']}}}val", "0")
            return int(raw_level), (
                num_id.attrib.get(f"{{{DOCX_NS['w']}}}val", "") if num_id is not None else None
            )
        if style_id.startswith("List"):
            return 0, None
        return None

    @staticmethod
    def _list_marker(paragraph: ElementTree.Element) -> str:
        num_id = paragraph.find("w:pPr/w:numPr/w:numId", DOCX_NS)
        if num_id is None:
            return "-"
        return num_id.attrib.get(f"{{{DOCX_NS['w']}}}val", "-")

    def _table_cell_text(
        self,
        cell: ElementTree.Element,
        revision_mode: str,
        parent_map: dict[int, ElementTree.Element],
    ) -> tuple[str, dict[str, bool]]:
        texts: list[str] = []
        has_insertions = False
        has_deletions = False
        for paragraph in cell.findall("w:p", DOCX_NS):
            paragraph_text, revision_flags = self._paragraph_text(
                paragraph,
                revision_mode,
                parent_map,
            )
            normalized = paragraph_text.strip()
            if normalized:
                texts.append(normalized)
            has_insertions = has_insertions or revision_flags["has_insertions"]
            has_deletions = has_deletions or revision_flags["has_deletions"]
        return "\n".join(texts), {
            "has_insertions": has_insertions,
            "has_deletions": has_deletions,
        }

    def _header_row_count(
        self,
        table: ElementTree.Element,
        row_entries: list[tuple[ExtractedElement, list[ExtractedElement]]],
    ) -> int:
        explicit_header_count = 0
        for row in table.findall("w:tr", DOCX_NS):
            row_props = row.find("w:trPr", DOCX_NS)
            if row_props is None or row_props.find("w:tblHeader", DOCX_NS) is None:
                break
            explicit_header_count += 1
        if explicit_header_count > 0:
            return explicit_header_count
        if len(row_entries) < 2:
            return 0
        first_row_cells = row_entries[0][1]
        second_row_cells = row_entries[1][1]
        if not first_row_cells or len(first_row_cells) != len(second_row_cells):
            return 0
        first_row_texts = [cell.text.strip() for cell in first_row_cells]
        second_row_texts = [cell.text.strip() for cell in second_row_cells]
        if any(not text for text in first_row_texts):
            return 0
        if all(self._looks_data_like(text) for text in first_row_texts):
            return 0
        if not all(len(text) <= 32 for text in first_row_texts):
            return 0
        if any(text.endswith(("。", ".", ":", "：")) for text in first_row_texts):
            return 0
        if first_row_texts == second_row_texts:
            return 0
        return 1

    @staticmethod
    def _looks_data_like(text: str) -> bool:
        normalized = text.strip()
        if not normalized:
            return False
        if re.fullmatch(r"[0-9０-９]+", normalized) is not None:
            return True
        if re.fullmatch(r"[0-9０-９]+(?:\.[0-9０-９]+)?", normalized) is not None:
            return True
        if re.fullmatch(r"[0-9０-９]{4}[-/][0-9０-９]{1,2}[-/][0-9０-９]{1,2}", normalized):
            return True
        return False

    @staticmethod
    def _should_include_text_node(
        node: ElementTree.Element,
        revision_mode: str,
        parent_map: dict[int, ElementTree.Element],
    ) -> bool:
        if revision_mode == "original" and DocxSourceExtractor._has_ancestor(
            node,
            "ins",
            parent_map,
        ):
            return False
        if revision_mode == "final" and DocxSourceExtractor._has_ancestor(
            node,
            "del",
            parent_map,
        ):
            return False
        return True

    @staticmethod
    def _should_include_deleted_text(
        node: ElementTree.Element,
        revision_mode: str,
        parent_map: dict[int, ElementTree.Element],
    ) -> bool:
        return revision_mode == "original" and DocxSourceExtractor._has_ancestor(
            node,
            "del",
            parent_map,
        )

    @staticmethod
    def _has_ancestor(
        node: ElementTree.Element,
        local_name: str,
        parent_map: dict[int, ElementTree.Element],
    ) -> bool:
        parent = parent_map.get(id(node))
        while parent is not None:
            if DocxSourceExtractor._local_name(parent.tag) == local_name:
                return True
            parent = parent_map.get(id(parent))
        return False

    @staticmethod
    def _build_parent_map(root: ElementTree.Element) -> dict[int, ElementTree.Element]:
        parent_map: dict[int, ElementTree.Element] = {}
        for parent in root.iter():
            for child in list(parent):
                parent_map[id(child)] = parent
        return parent_map

    @staticmethod
    def _revision_metadata(revision_flags: dict[str, bool], revision_mode: str) -> dict[str, str]:
        return {
            "docx_revision_mode": revision_mode,
            "has_insertions": str(revision_flags["has_insertions"]).lower(),
            "has_deletions": str(revision_flags["has_deletions"]).lower(),
        }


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


class StructuredExtractedDocumentCanonicalizer(BaseDocumentParser):
    """structured extracted document を canonical block へ変換する。"""

    CANONICAL_BLOCK_TYPES: dict[str, DocumentBlockType] = {
        "heading": "heading",
        "paragraph": "paragraph",
        "list_item": "list_item",
        "table": "table",
        "table_row": "table_row",
        "table_cell": "table_cell",
        "note": "note",
        "code_block": "code_block",
        "unknown": "unknown",
    }

    def canonicalize(self, extracted_document: ExtractedDocument) -> DocumentParseResult:
        blocks: list[DocumentBlock] = []
        block_ids_by_element_id: dict[str, str] = {}
        sequence = 1

        for element in extracted_document.elements:
            block_type = self.CANONICAL_BLOCK_TYPES.get(element.element_type)
            if block_type is None:
                continue
            block_id = f"B-{sequence:03d}"
            parent_block_id = (
                block_ids_by_element_id.get(element.parent_element_id)
                if element.parent_element_id is not None
                else None
            )
            metadata = dict(element.metadata)
            metadata["extraction_method"] = element.provenance.extraction_method
            blocks.append(
                self._make_block(
                    block_id=block_id,
                    block_type=block_type,
                    text=element.text,
                    source_ref=extracted_document.source_ref,
                    sequence=sequence,
                    span=element.provenance.span,
                    parent_block_id=parent_block_id,
                    depth=element.depth,
                    heading_path=list(element.heading_path),
                    source_artifact_id=extracted_document.artifact_id,
                    source_element_ids=[element.element_id],
                    metadata=metadata,
                )
            )
            block_ids_by_element_id[element.element_id] = block_id
            sequence += 1

        return DocumentParseResult(
            source_ref=extracted_document.source_ref,
            source_artifact_id=extracted_document.artifact_id,
            extracted_document_id=extracted_document.extracted_document_id,
            blocks=blocks,
        )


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
        self.docx_extractor = DocxSourceExtractor()
        self.structured_canonicalizer = StructuredExtractedDocumentCanonicalizer()
        default_route = ArtifactRoute(
            extractor=self.extractor,
            canonicalizer=self.canonicalizer,
        )
        self.route_registry = ArtifactRouteRegistry(default_route=default_route)
        self.route_registry.register("markdown", default_route)
        self.route_registry.register(
            "plain_text",
            ArtifactRoute(
                extractor=TextSourceExtractor(),
                canonicalizer=MarkdownExtractedDocumentCanonicalizer(
                    parser=PlainTextDocumentParser(),
                ),
            ),
        )
        self.route_registry.register(
            "docx",
            ArtifactRoute(
                extractor=self.docx_extractor,
                canonicalizer=self.structured_canonicalizer,
            ),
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
        route = self.route_registry.resolve(source_artifact.format)
        extracted_document = route.extractor.extract(source_artifact)
        return route.canonicalizer.canonicalize(extracted_document)
