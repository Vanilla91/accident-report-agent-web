"""Word template parser.

Extracts document structure: headings, placeholders, and their relationships.
"""
from __future__ import annotations

from pathlib import Path
from docx import Document
from docx.document import Document as DocxDocument
from docx.table import _Cell, Table
from docx.text.paragraph import Paragraph
from app.models import TemplateStructure, HeadingInfo, PlaceholderInfo
from app.heading_detect import detect_heading_level, build_heading_info
from app.placeholder import extract_placeholders, build_placeholder_info


def _iter_block_items(parent: DocxDocument | _Cell):
    """Yield paragraphs and tables in document order, including nested cells."""
    parent_elm = parent.element.body if isinstance(parent, DocxDocument) else parent._tc
    for child in parent_elm.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, parent)
        elif child.tag.endswith("}tbl"):
            table = Table(child, parent)
            yield table
            for row in table.rows:
                for cell in row.cells:
                    yield from _iter_block_items(cell)


def _iter_story_paragraphs(doc):
    """Yield all paragraphs from body, tables, headers, and footers."""
    yield from _iter_block_items(doc)
    for section in doc.sections:
        for container in (
            section.header,
            section.first_page_header,
            section.even_page_header,
            section.footer,
            section.first_page_footer,
            section.even_page_footer,
        ):
            for para in container.paragraphs:
                yield para
            for table in container.tables:
                for row in table.rows:
                    for cell in row.cells:
                        yield from _iter_block_items(cell)


def parse_template(filepath: Path) -> TemplateStructure:
    """Parse a Word template and extract its structure.

    Args:
        filepath: Path to the .docx template file.

    Returns:
        TemplateStructure with headings and placeholders.
    """
    doc = Document(str(filepath))
    headings: list[HeadingInfo] = []
    placeholders: list[PlaceholderInfo] = []

    current_heading = ""
    current_level = 0

    paragraph_count = 0
    for i, para in enumerate(p for p in _iter_story_paragraphs(doc) if isinstance(p, Paragraph)):
        paragraph_count += 1
        text = para.text.strip()
        if not text:
            continue

        style_name = para.style.name if para.style else ""

        # Check if this paragraph is a heading
        level = detect_heading_level(text, style_name)
        if level > 0:
            heading = build_heading_info(text, i, style_name)
            headings.append(heading)
            current_heading = text
            current_level = level
            continue

        # Check for placeholders in the paragraph
        found = extract_placeholders(text)
        for full_tag, key in found:
            info = build_placeholder_info(
                key=key,
                full_tag=full_tag,
                heading_context=current_heading,
                heading_level=current_level,
            )
            placeholders.append(info)

    return TemplateStructure(
        filename=filepath.name,
        headings=headings,
        placeholders=placeholders,
        paragraph_count=paragraph_count,
    )


def get_template_paragraphs(filepath: Path) -> list[dict]:
    """Get all paragraphs with style info for reconstruction.

    Returns list of dicts with: index, text, style_name, alignment, runs_info.
    """
    doc = Document(str(filepath))
    result = []

    for i, para in enumerate(p for p in _iter_story_paragraphs(doc) if isinstance(p, Paragraph)):
        runs_info = []
        for run in para.runs:
            runs_info.append({
                "text": run.text,
                "bold": run.bold,
                "italic": run.italic,
                "underline": run.underline,
                "font_name": run.font.name,
                "font_size": run.font.size,
            })

        result.append({
            "index": i,
            "text": para.text,
            "style_name": para.style.name if para.style else "",
            "alignment": str(para.alignment) if para.alignment else "LEFT",
            "runs": runs_info,
        })

    return result
