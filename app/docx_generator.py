"""Word report generator.

Replaces placeholders in the template with generated text and images,
preserving the original document styles.
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Cm
from docx.table import _Cell, Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from PIL import Image

from app.config import settings
from app.placeholder import PLACEHOLDER_RE, classify_placeholder, PlaceholderType

FIGURE_NUMBER_TOKEN = "{FIGURE_NUMBER}"
ImagePathValue = Path | list[Path]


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


def _iter_all_paragraphs(doc):
    """Yield paragraphs from body, tables, headers, and footers."""
    for item in _iter_block_items(doc):
        if isinstance(item, Paragraph):
            yield item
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
                        for item in _iter_block_items(cell):
                            if isinstance(item, Paragraph):
                                yield item


def _calc_image_size(image_path: Path, max_w: float = 14.0, max_h: float = 9.0) -> tuple[float, float]:
    """Return (width_cm, height_cm) for an image, capped at max dimensions."""
    with Image.open(image_path) as img:
        pw, ph = img.size
    ratio = pw / ph if ph > 0 else 1.0
    w = min(max_w, pw / 37.8)  # rough px → cm
    h = w / ratio
    if h > max_h:
        h = max_h
        w = h * ratio
    return w, h


def generate_report(
    template_path: Path,
    generated_texts: dict[str, str],
    image_paths: dict[str, ImagePathValue],
    image_captions: dict[str, str | list[str]] | None = None,
    enabled_placeholders: set[str] | None = None,
    extra_images: list[dict] | None = None,
    output_filename: str | None = None,
) -> Path:
    """Generate a report by replacing all placeholders in the template.

    Args:
        template_path: Path to the .docx template.
        generated_texts: placeholder_key → replacement text.
        image_paths: image_placeholder_key → path or paths to image file.
        image_captions: image placeholder key → generated caption title(s).
        enabled_placeholders: Placeholder keys enabled by user. Disabled keys are cleared.
        extra_images: Additional images with path, title, and heading fields.
        output_filename: Optional base name (without .docx).

    Returns:
        Path to the saved .docx file.
    """
    doc = Document(str(template_path))
    enabled = enabled_placeholders
    captions = image_captions or {}

    for para in _iter_all_paragraphs(doc):
        text = para.text
        if not text.strip():
            continue

        matches = list(PLACEHOLDER_RE.finditer(text))
        if not matches:
            continue

        _replace_paragraph_placeholders(para, matches, generated_texts, image_paths, captions, enabled)

    _insert_extra_images(doc, extra_images or [])
    _renumber_figure_captions(doc)

    if output_filename is None:
        output_filename = uuid.uuid4().hex[:8]

    output_path = settings.OUTPUT_DIR / f"{output_filename}.docx"
    doc.save(str(output_path))
    return output_path


def _replace_paragraph_placeholders(
    para,
    matches: list[re.Match],
    texts: dict[str, str],
    image_paths: dict[str, ImagePathValue],
    image_captions: dict[str, str | list[str]],
    enabled_placeholders: set[str] | None,
) -> None:
    """Replace text and image placeholders in one paragraph."""
    has_images = any(classify_placeholder(m.group(1)) == PlaceholderType.IMAGE for m in matches)
    if has_images:
        _handle_mixed_placeholders(para, matches, texts, image_paths, image_captions, enabled_placeholders)
    else:
        _handle_text_placeholders(para, matches, texts, enabled_placeholders)


def _handle_text_placeholders(
    para,
    matches: list[re.Match],
    texts: dict[str, str],
    enabled_placeholders: set[str] | None,
) -> None:
    """Replace text placeholders in a paragraph.

    Rebuilds the paragraph content by joining parts between placeholders
    with their replacement text. Preserves style from the first run.
    """
    original = para.text
    parts: list[str] = []
    cursor = 0

    for m in matches:
        key = m.group(1)
        parts.append(original[cursor:m.start()])
        if _is_enabled(key, enabled_placeholders):
            parts.append(texts.get(key, f"[未填写: {key}]"))
        cursor = m.end()
    parts.append(original[cursor:])

    _apply_text_to_paragraph(para, "".join(parts))


def _handle_mixed_placeholders(
    para,
    matches: list[re.Match],
    texts: dict[str, str],
    image_paths: dict[str, ImagePathValue],
    image_captions: dict[str, str | list[str]],
    enabled_placeholders: set[str] | None,
) -> None:
    """Replace text and image placeholders, including tags split across runs."""
    original = para.text
    style_source = para.runs[0] if para.runs else None
    placeholder_styles = {
        m.group(0): _find_placeholder_style_source(para, m.group(0))
        for m in matches
    }

    for run in para.runs:
        run.text = ""

    cursor = 0
    for m in matches:
        key = m.group(1)
        if m.start() > cursor:
            _add_text_run(para, original[cursor:m.start()], style_source)

        if not _is_enabled(key, enabled_placeholders):
            cursor = m.end()
            continue

        if classify_placeholder(key) == PlaceholderType.IMAGE:
            paths = _get_image_paths(image_paths, key)
            if paths:
                placeholder_style = placeholder_styles.get(m.group(0)) or style_source
                _add_image_group_to_paragraph(para, paths, placeholder_style)
                caption_title = _get_caption_title(image_captions, key, 0)
                if caption_title:
                    _add_caption_after(para, caption_title, placeholder_style)
            else:
                _add_text_run(para, f"[图片缺失: {key}]", style_source)
        else:
            _add_text_run(para, texts.get(key, f"[未填写: {key}]"), style_source)

        cursor = m.end()

    if cursor < len(original):
        _add_text_run(para, original[cursor:], style_source)


def _apply_text_to_paragraph(para: Paragraph, text: str) -> None:
    """Write text into Word paragraphs, preserving real paragraph breaks."""
    text = _normalize_replacement_text(text)
    parts = text.split("\n") if "\n" in text else [text]
    runs = para.runs
    if runs:
        runs[0].text = parts[0]
        for run in runs[1:]:
            run.text = ""
    else:
        para.add_run(parts[0])

    anchor = para
    for part in parts[1:]:
        if not part.strip():
            continue
        new_para = _insert_paragraph_after(anchor, part)
        new_para.style = para.style
        new_para.alignment = para.alignment
        anchor = new_para


def _normalize_replacement_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in text.split("\n")]
    normalized: list[str] = []
    blank_seen = False
    for line in lines:
        if not line:
            if normalized and not blank_seen:
                normalized.append("")
            blank_seen = True
            continue
        normalized.append(line)
        blank_seen = False
    while normalized and not normalized[-1]:
        normalized.pop()
    return "\n".join(normalized).strip()


def _add_text_run(para, text: str, style_source: Run | None) -> None:
    if not text:
        return
    run = para.add_run(text)
    _copy_run_format(style_source, run)


def _find_placeholder_style_source(para: Paragraph, full_tag: str) -> Run | None:
    for run in para.runs:
        if full_tag in run.text:
            return run
    return None


def _copy_run_format(source: Run | None, target: Run) -> None:
    """Copy common character formatting from an existing run."""
    if source is None:
        return
    target.bold = source.bold
    target.italic = source.italic
    target.underline = source.underline
    target.style = source.style
    target.font.name = source.font.name
    target.font.size = source.font.size
    if source.font.color.rgb:
        target.font.color.rgb = source.font.color.rgb


def _is_enabled(key: str, enabled_placeholders: set[str] | None) -> bool:
    return enabled_placeholders is None or key in enabled_placeholders


def _get_image_paths(image_paths: dict[str, ImagePathValue], key: str) -> list[Path]:
    value = image_paths.get(key)
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    return [Path(path) for path in values if Path(path).exists()]


def _get_caption_title(image_captions: dict[str, str | list[str]], key: str, index: int) -> str:
    value = image_captions.get(key, "")
    if isinstance(value, list):
        if index < len(value):
            return value[index]
        return value[-1] if value else ""
    return value


def _add_image_to_paragraph(para, image_path: Path, style_source: Run | None = None) -> None:
    w_cm, h_cm = _calc_image_size(image_path)
    img_run = para.add_run()
    _copy_run_format(style_source, img_run)
    img_run.add_picture(str(image_path), width=Cm(w_cm), height=Cm(h_cm))


def _add_image_group_to_paragraph(para, image_paths: list[Path], style_source: Run | None = None) -> None:
    """Insert one or more images as a same-sized row."""
    count = max(1, len(image_paths))
    if count == 1:
        _add_image_to_paragraph(para, image_paths[0], style_source)
        return

    width_cm = max(3.0, min(6.8, (14.0 - 0.4 * (count - 1)) / count))
    height_cm = min(5.0, width_cm * 0.75)
    for index, image_path in enumerate(image_paths):
        if index > 0:
            para.add_run("  ")
        img_run = para.add_run()
        _copy_run_format(style_source, img_run)
        img_run.add_picture(str(image_path), width=Cm(width_cm), height=Cm(height_cm))


def _add_caption_after(para: Paragraph, title: str, style_source: Run | None = None) -> Paragraph:
    caption = _insert_paragraph_after(para, f"图 {FIGURE_NUMBER_TOKEN} {title}")
    caption.style = para.style
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if caption.runs:
        _copy_run_format(style_source, caption.runs[0])
    return caption


def _insert_extra_images(doc, extra_images: list[dict]) -> None:
    anchors = _build_heading_anchor_map(doc)
    last_anchor_by_heading: dict[str, Paragraph] = {}

    for item in extra_images:
        image_path = item.get("path")
        if not image_path:
            continue
        image_path = Path(image_path)
        if not image_path.exists():
            continue

        heading = item.get("heading", "")
        title = item.get("title") or image_path.stem
        anchor = last_anchor_by_heading.get(heading) or anchors.get(heading) or _last_body_paragraph(doc)

        image_para = _insert_paragraph_after(anchor)
        image_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_image_to_paragraph(image_para, image_path)
        caption = _add_caption_after(image_para, title)
        last_anchor_by_heading[heading] = caption


def _build_heading_anchor_map(doc) -> dict[str, Paragraph]:
    anchors: dict[str, Paragraph] = {}
    for para in _iter_all_paragraphs(doc):
        text = para.text.strip()
        if text and text not in anchors:
            anchors[text] = para
    return anchors


def _last_body_paragraph(doc) -> Paragraph:
    if doc.paragraphs:
        return doc.paragraphs[-1]
    return doc.add_paragraph()


def _insert_paragraph_after(paragraph: Paragraph, text: str = "") -> Paragraph:
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    new_para = Paragraph(new_p, paragraph._parent)
    if text:
        new_para.add_run(text)
    return new_para


def _renumber_figure_captions(doc) -> None:
    index = 1
    for para in _iter_all_paragraphs(doc):
        text = para.text.strip()
        if FIGURE_NUMBER_TOKEN not in text and not re.match(r"^图\s*\d+\b", text):
            continue
        if FIGURE_NUMBER_TOKEN in text:
            for run in para.runs:
                if FIGURE_NUMBER_TOKEN in run.text:
                    run.text = run.text.replace(FIGURE_NUMBER_TOKEN, str(index))
        else:
            _replace_caption_prefix(para, index)
        index += 1


def _replace_caption_prefix(para: Paragraph, index: int) -> None:
    original = para.text
    updated = re.sub(r"^图\s*\d+\s*", f"图 {index} ", original, count=1)
    if updated != original:
        _apply_text_to_paragraph(para, updated)
