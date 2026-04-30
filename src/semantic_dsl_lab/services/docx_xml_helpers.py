import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from semantic_dsl_lab.models.extracted_document import ExtractedElement

DOCX_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def read_document_xml(path: Path) -> bytes:
    with zipfile.ZipFile(path) as archive:
        return archive.read("word/document.xml")


def local_name(tag: str) -> str:
    return tag.rsplit("}", maxsplit=1)[-1]


def build_parent_map(root: ElementTree.Element) -> dict[int, ElementTree.Element]:
    parent_map: dict[int, ElementTree.Element] = {}
    for parent in root.iter():
        for child in list(parent):
            parent_map[id(child)] = parent
    return parent_map


def paragraph_text(
    paragraph: ElementTree.Element,
    revision_mode: str,
    parent_map: dict[int, ElementTree.Element],
) -> tuple[str, dict[str, bool]]:
    texts: list[str] = []
    has_insertions = False
    has_deletions = False
    for node in paragraph.iter():
        node_name = local_name(node.tag)
        if node_name == "ins":
            has_insertions = True
            continue
        if node_name == "del":
            has_deletions = True
            continue
        if node_name == "t" and node.text and should_include_text_node(
            node,
            revision_mode,
            parent_map,
        ):
            texts.append(node.text)
        elif (
            node_name == "delText"
            and node.text
            and should_include_deleted_text(node, revision_mode, parent_map)
        ):
            texts.append(node.text)
        elif node_name == "tab":
            texts.append("\t")
        elif node_name == "br":
            texts.append("\n")
    return "".join(texts), {
        "has_insertions": has_insertions,
        "has_deletions": has_deletions,
    }


def paragraph_style_id(paragraph: ElementTree.Element) -> str:
    style = paragraph.find("w:pPr/w:pStyle", DOCX_NS)
    if style is None:
        return ""
    return style.attrib.get(f"{{{DOCX_NS['w']}}}val", "")


def heading_level(style_id: str) -> int:
    match = re.search(r"(\d+)$", style_id)
    if match is None:
        return 1
    return max(1, int(match.group(1)))


def list_info(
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


def list_marker(paragraph: ElementTree.Element) -> str:
    num_id = paragraph.find("w:pPr/w:numPr/w:numId", DOCX_NS)
    if num_id is None:
        return "-"
    return num_id.attrib.get(f"{{{DOCX_NS['w']}}}val", "-")


def table_cell_text(
    cell: ElementTree.Element,
    revision_mode: str,
    parent_map: dict[int, ElementTree.Element],
) -> tuple[str, dict[str, bool]]:
    texts: list[str] = []
    has_insertions = False
    has_deletions = False
    for paragraph in cell.findall("w:p", DOCX_NS):
        fragment_text, revision_flags = paragraph_text(paragraph, revision_mode, parent_map)
        normalized = fragment_text.strip()
        if normalized:
            texts.append(normalized)
        has_insertions = has_insertions or revision_flags["has_insertions"]
        has_deletions = has_deletions or revision_flags["has_deletions"]
    return "\n".join(texts), {
        "has_insertions": has_insertions,
        "has_deletions": has_deletions,
    }


def header_row_count(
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
    if all(looks_data_like(text) for text in first_row_texts):
        return 0
    if not all(len(text) <= 32 for text in first_row_texts):
        return 0
    if any(text.endswith(("。", ".", ":", "：")) for text in first_row_texts):
        return 0
    if first_row_texts == second_row_texts:
        return 0
    return 1


def looks_data_like(text: str) -> bool:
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


def should_include_text_node(
    node: ElementTree.Element,
    revision_mode: str,
    parent_map: dict[int, ElementTree.Element],
) -> bool:
    if revision_mode == "original" and has_ancestor(node, "ins", parent_map):
        return False
    if revision_mode == "final" and has_ancestor(node, "del", parent_map):
        return False
    return True


def should_include_deleted_text(
    node: ElementTree.Element,
    revision_mode: str,
    parent_map: dict[int, ElementTree.Element],
) -> bool:
    return revision_mode == "original" and has_ancestor(node, "del", parent_map)


def has_ancestor(
    node: ElementTree.Element,
    ancestor_name: str,
    parent_map: dict[int, ElementTree.Element],
) -> bool:
    parent = parent_map.get(id(node))
    while parent is not None:
        if local_name(parent.tag) == ancestor_name:
            return True
        parent = parent_map.get(id(parent))
    return False


def revision_metadata(revision_flags: dict[str, bool], revision_mode: str) -> dict[str, str]:
    return {
        "docx_revision_mode": revision_mode,
        "has_insertions": str(revision_flags["has_insertions"]).lower(),
        "has_deletions": str(revision_flags["has_deletions"]).lower(),
    }
