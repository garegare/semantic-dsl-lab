from pathlib import Path
from xml.etree import ElementTree

from semantic_dsl_lab.models.extracted_document import (
    ExtractedDocument,
    ExtractedElement,
    ExtractionProvenance,
)
from semantic_dsl_lab.models.source_artifact import SourceArtifact
from semantic_dsl_lab.services.docx_xml_helpers import (
    DOCX_NS,
    build_parent_map,
    header_row_count,
    heading_level,
    list_info,
    list_marker,
    local_name,
    paragraph_style_id,
    paragraph_text,
    read_document_xml,
    revision_metadata,
    table_cell_text,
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
        document_xml = read_document_xml(Path(source_artifact.path))
        root = ElementTree.fromstring(document_xml)
        parent_map = build_parent_map(root)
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
            tag = local_name(child.tag)
            if tag == "p":
                paragraph_index += 1
                text, revision_flags = paragraph_text(child, revision_mode, parent_map)
                tracked_changes_detected = tracked_changes_detected or any(revision_flags.values())
                style_id = paragraph_style_id(child)
                paragraph_list_info = list_info(child, style_id)
                if not text.strip():
                    continue
                element_id = f"E-{element_index:03d}"
                element_index += 1
                if style_id.startswith("Heading"):
                    level = heading_level(style_id)
                    heading_path = heading_path[: level - 1] + [text.strip()]
                    list_stack.clear()
                    elements.append(
                        ExtractedElement(
                            element_id=element_id,
                            element_type="heading",
                            text=text.strip(),
                            heading_path=list(heading_path),
                            depth=level,
                            metadata={
                                "style_id": style_id,
                                **revision_metadata(revision_flags, revision_mode),
                            },
                            provenance=ExtractionProvenance(
                                artifact_id=source_artifact.artifact_id,
                                extraction_method="docx_xml",
                                evidence_refs=[f"word/document.xml:p[{paragraph_index}]"],
                            ),
                        )
                    )
                    continue

                if paragraph_list_info is not None:
                    list_level, list_num_id = paragraph_list_info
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
                                "marker": list_marker(child),
                                **revision_metadata(revision_flags, revision_mode),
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
                            **revision_metadata(revision_flags, revision_mode),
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
                    cell_text, revision_flags = table_cell_text(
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
                                **revision_metadata(revision_flags, revision_mode),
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
                        **revision_metadata(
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

            resolved_header_row_count = header_row_count(child, row_entries)
            ordered_child_elements = []
            for row_position, (row_element, row_cell_elements) in enumerate(row_entries, start=1):
                row_role = "header" if row_position <= resolved_header_row_count else "body"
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
                        "has_header": str(resolved_header_row_count > 0).lower(),
                        "header_row_count": str(resolved_header_row_count),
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
