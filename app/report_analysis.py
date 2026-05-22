"""Accident report metadata extraction, normalization, and export helpers."""
from __future__ import annotations

import re
import zipfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.text.paragraph import Paragraph


ANALYSIS_FIELDS = [
    "解体时间",
    "故障线路",
    "故障时间",
    "投运时间",
    "所属线路故障次数",
    "电缆运行环境",
    "电缆故障原因",
]

IMPORT_TEXT_FIELDS = [
    "故障概况",
    "故障发生过程",
]

IMAGE_TOPICS = [
    "运行单线图",
    "故障现场照片",
    "故障点照片",
]

CAUSE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("制作工艺不良接头进水", ("制作工艺", "施工工艺", "中间接头", "接头", "进水", "水汽", "受潮")),
    ("施工时外护套破损本体进水", ("外护套", "护套破损", "本体", "进水", "受潮")),
    ("外力破坏导致电缆受损", ("外力", "机械破坏", "挖掘", "顶管", "施工破坏", "受损")),
    ("长期过负荷导致绝缘劣化", ("过负荷", "过载", "长期运行", "绝缘劣化", "老化")),
    ("附件密封不良受潮", ("密封", "附件", "受潮", "潮气", "进水")),
    ("电缆本体绝缘缺陷", ("本体", "绝缘缺陷", "击穿", "树枝", "局放")),
]


def get_docx_text(path: Path) -> str:
    doc = Document(str(path))
    parts: list[str] = []
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            parts.append(paragraph.text.strip())
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" ".join(cells))
    return "\n".join(parts)


def extract_report_metadata(text: str) -> dict[str, str]:
    fields = {field: _extract_field(text, field) for field in ANALYSIS_FIELDS if field != "电缆故障原因"}
    cause_source = _extract_field(text, "电缆故障原因") or _extract_cause_context(text)
    fields["电缆故障原因"] = normalize_fault_cause(cause_source or text)
    return fields


def extract_import_fields(text: str) -> dict[str, str]:
    result = {field: _extract_field(text, field) for field in IMPORT_TEXT_FIELDS}
    if not result["故障概况"]:
        result["故障概况"] = _extract_section(text, ("故障概况", "事故概况", "基本情况"), ("故障发生过程", "故障经过", "原因分析", "解体"))
    if not result["故障发生过程"]:
        result["故障发生过程"] = _extract_section(text, ("故障发生过程", "故障经过", "事故经过"), ("解体", "原因分析", "结论", "整改"))
    return result


def normalize_fault_cause(text: str) -> str:
    normalized = re.sub(r"\s+", "", text or "")
    for cause, keywords in CAUSE_RULES:
        if all(keyword in normalized for keyword in keywords[:2]) and any(keyword in normalized for keyword in keywords[2:]):
            return cause
    for cause, keywords in CAUSE_RULES:
        hits = sum(1 for keyword in keywords if keyword in normalized)
        if hits >= 2:
            return cause
    return "原因待确认"


def extract_docx_images(path: Path, output_dir: Path) -> list[dict]:
    """Extract images from a docx file and assign simple stable topics."""
    doc = Document(str(path))
    context_by_rid = _image_context_by_rid(doc)
    images: list[dict] = []
    for rel in doc.part.rels.values():
        if "image" not in rel.reltype:
            continue
        rid = rel.rId
        blob = rel.target_part.blob
        ext = _image_extension(rel.target_part.content_type)
        topic = _classify_image_topic(context_by_rid.get(rid, ""), len(images))
        filename = f"imported_{datetime.now().strftime('%Y%m%d%H%M%S')}_{len(images) + 1}{ext}"
        filepath = output_dir / filename
        filepath.write_bytes(blob)
        images.append({
            "filename": filename,
            "topic": topic,
            "context": context_by_rid.get(rid, ""),
        })
    return images


def build_excel_bytes(rows: list[dict], fields: list[str] | None = None) -> bytes:
    fields = fields or ["报告标题", *ANALYSIS_FIELDS, "生成账号", "生成时间", "文件名"]
    sheet_xml = _build_sheet_xml(rows, fields)
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="管理模块数据" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""
    workbook_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>"""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buffer.getvalue()


def _extract_field(text: str, label: str) -> str:
    patterns = [
        rf"{re.escape(label)}\s*[:：]\s*([^\n\r。；;]+)",
        rf"{re.escape(label)}\s*[为是]\s*([^\n\r。；;]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()
    return ""


def _extract_section(text: str, starts: tuple[str, ...], stops: tuple[str, ...]) -> str:
    for start in starts:
        start_match = re.search(re.escape(start), text)
        if not start_match:
            continue
        section = text[start_match.end():]
        stop_positions = [m.start() for stop in stops if (m := re.search(re.escape(stop), section))]
        if stop_positions:
            section = section[:min(stop_positions)]
        return _compact_section(section)
    return ""


def _extract_cause_context(text: str) -> str:
    return _extract_section(text, ("故障原因", "原因分析", "解体结论", "结论"), ("整改", "建议", "附件"))


def _compact_section(text: str, max_len: int = 800) -> str:
    lines = [line.strip(" ：:") for line in text.splitlines() if line.strip(" ：:")]
    return "\n".join(lines)[:max_len]


def _image_context_by_rid(doc) -> dict[str, str]:
    result: dict[str, str] = {}
    previous_text = ""
    for para in doc.paragraphs:
        current_text = para.text.strip()
        for rid in _paragraph_image_rids(para):
            context = " ".join(part for part in (previous_text, current_text) if part)
            result[rid] = context
        if current_text:
            previous_text = current_text
    return result


def _paragraph_image_rids(para: Paragraph) -> list[str]:
    rids: list[str] = []
    for blip in para._p.xpath(".//a:blip"):
        rid = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
        if rid:
            rids.append(rid)
    return rids


def _classify_image_topic(context: str, index: int) -> str:
    for topic in IMAGE_TOPICS:
        if topic in context:
            return topic
    if index < len(IMAGE_TOPICS):
        return IMAGE_TOPICS[index]
    return f"导入图片{index + 1}"


def _image_extension(content_type: str) -> str:
    mapping = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/gif": ".gif",
        "image/bmp": ".bmp",
    }
    return mapping.get(content_type, ".png")


def _build_sheet_xml(rows: list[dict], fields: list[str]) -> str:
    xml_rows = [_xlsx_row(1, fields)]
    for row_index, row in enumerate(rows, start=2):
        xml_rows.append(_xlsx_row(row_index, [row.get(field, "") for field in fields]))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>'
        + "".join(xml_rows)
        + "</sheetData></worksheet>"
    )


def _xlsx_row(row_index: int, values: list[str]) -> str:
    cells = []
    for col_index, value in enumerate(values, start=1):
        ref = f"{_column_name(col_index)}{row_index}"
        cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value or ""))}</t></is></c>')
    return f'<row r="{row_index}">{"".join(cells)}</row>'


def _column_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name
