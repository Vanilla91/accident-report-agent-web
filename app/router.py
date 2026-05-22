"""FastAPI routes for template upload and report generation."""
from __future__ import annotations

import uuid
import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, UploadFile, HTTPException, Query
from fastapi.responses import FileResponse, Response

from app.config import settings
from app.models import (
    TemplateUploadResponse,
    GenerateRequest,
    GenerateResponse,
)
from app.docx_parser import parse_template
from app.docx_generator import generate_report
from app.llm_client import generate_full_report, get_model_name
from app.placeholder import make_label
from app.auth_store import (
    delete_shared_template_record,
    list_accident_metadata,
    list_shared_templates,
    record_accident_metadata,
    record_report,
    record_shared_template,
)
from app.report_analysis import (
    ANALYSIS_FIELDS,
    build_excel_bytes,
    extract_docx_images,
    extract_import_fields,
    extract_report_metadata,
    get_docx_text,
)

router = APIRouter(prefix="/api")
GENERATION_PROGRESS: dict[str, dict] = {}


def _parse_uploaded_image_stem(stem: str) -> tuple[str, int | None, str]:
    """Parse frontend names: placeholder__index__original-stem."""
    parts = stem.split("__", 2)
    if len(parts) == 3 and parts[1].isdigit():
        return parts[0], int(parts[1]) + 1, parts[2]
    return stem, None, stem


def _safe_filename_part(text: str, fallback: str = "事故报告") -> str:
    text = (text or "").strip()
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r'[<>:"/\\|?*]+', "", text)
    text = re.sub(r"\s+", "", text)
    text = text.strip(" ._")
    return (text or fallback)[:80]


def _safe_docx_filename(filename: str) -> str:
    name = Path(filename or "").name
    if not name.lower().endswith(".docx"):
        raise HTTPException(400, "仅支持 .docx 格式的 Word 模板文件")
    stem = re.sub(r'[<>:"/\\|?*]+', "", Path(name).stem)
    stem = re.sub(r"[\r\n\t]+", " ", stem).strip(" ._")
    stem = (stem or "模板")[:80]
    return f"{stem}.docx"


def _resolve_template_path(template_filename: str) -> Path:
    for directory in (settings.UPLOAD_DIR, settings.TEMPLATES_DIR):
        candidate = directory / Path(template_filename).name
        if candidate.exists():
            return candidate
    raise HTTPException(404, f"模板文件不存在: {template_filename}")


def _infer_report_title(structure, generated_texts: dict[str, str], user_texts: dict[str, str], template_path: Path) -> str:
    title_keywords = ("报告标题", "报告名称", "标题", "文件名", "文件名称")
    device_keywords = ("设备名称", "故障设备", "线路名称")
    values = {**generated_texts, **user_texts}

    for keywords in (title_keywords, device_keywords):
        for placeholder in structure.placeholders:
            label = placeholder.label or make_label(placeholder.key)
            if any(keyword in label for keyword in keywords):
                value = values.get(placeholder.key, "").strip()
                if value:
                    return value

    for key, value in values.items():
        label = make_label(key)
        if "报告" in label and value.strip():
            return value.strip()

    return template_path.stem.split("_", 1)[-1]


def _remove_old_reports_with_title(report_title: str, keep_filename: str = "") -> None:
    from app.auth_store import list_reports

    for report in list_reports():
        if report.get("report_title") != report_title:
            continue
        filename = report.get("filename", "")
        if not filename or filename == keep_filename:
            continue
        old_path = settings.OUTPUT_DIR / filename
        if old_path.exists():
            try:
                old_path.unlink()
            except OSError:
                pass


@router.get("/health")
async def health_check():
    return {
        "status": "ok",
        "api_configured": settings.is_configured,
        "configured_model": settings.DEEPSEEK_MODEL,
        "effective_model": get_model_name(),
    }


@router.get("/progress/{progress_id}")
async def get_progress(progress_id: str):
    return GENERATION_PROGRESS.get(progress_id, {
        "status": "unknown",
        "percent": 0,
        "message": "未找到生成任务",
        "current": 0,
        "total": 0,
    })


@router.get("/templates")
async def templates():
    return {
        "templates": [
            item
            for item in list_shared_templates()
            if (settings.TEMPLATES_DIR / item["filename"]).exists()
        ]
    }


@router.post("/templates", response_model=TemplateUploadResponse)
async def upload_shared_template(
    file: UploadFile = File(...),
    uploaded_by: str = Form(default="unknown"),
    role: str = Form(default="user"),
):
    """Upload a reusable Word template for all users."""
    if role not in {"super_admin", "admin"}:
        raise HTTPException(403, "仅超管和管理员可以上传共享模板")
    safe_name = _safe_docx_filename(file.filename or "")
    filepath = settings.TEMPLATES_DIR / safe_name
    content = await file.read()

    if len(content) > settings.MAX_UPLOAD_SIZE:
        raise HTTPException(400, f"文件大小超过限制 ({settings.MAX_UPLOAD_SIZE // 1024 // 1024} MB)")

    filepath.write_bytes(content)

    try:
        structure = parse_template(filepath)
    except Exception as e:
        filepath.unlink(missing_ok=True)
        raise HTTPException(400, f"模板解析失败: {e}")

    record_shared_template(safe_name, uploaded_by)
    return TemplateUploadResponse(
        success=True,
        filename=safe_name,
        structure=structure,
        message=f"共享模板已保存，检测到 {len(structure.headings)} 个标题、{len(structure.placeholders)} 个占位符",
    )


@router.get("/templates/{filename}/parse", response_model=TemplateUploadResponse)
async def parse_shared_template(filename: str):
    safe_name = Path(filename).name
    filepath = settings.TEMPLATES_DIR / safe_name
    if not filepath.exists():
        raise HTTPException(404, f"共享模板不存在: {safe_name}")
    try:
        structure = parse_template(filepath)
    except Exception as e:
        raise HTTPException(400, f"模板解析失败: {e}")
    return TemplateUploadResponse(
        success=True,
        filename=safe_name,
        structure=structure,
        message=f"已选择共享模板：{safe_name}",
    )


@router.delete("/templates/{filename}")
async def delete_shared_template(filename: str, role: str = Query(default="user")):
    if role != "super_admin":
        raise HTTPException(403, "仅超管可以删除共享模板")
    safe_name = Path(filename).name
    filepath = settings.TEMPLATES_DIR / safe_name
    if filepath.exists():
        filepath.unlink()
    delete_shared_template_record(safe_name)
    return {"success": True, "message": f"共享模板已删除：{safe_name}"}


@router.get("/accident-records")
async def accident_records(role: str = Query(default="user")):
    if role not in {"super_admin", "admin"}:
        raise HTTPException(403, "仅管理员和超管可以访问管理模块数据")
    records = []
    for row in list_accident_metadata():
        records.append({
            "文件名": row["report_filename"],
            "报告标题": row["report_title"],
            "生成账号": row["generated_by"],
            "模板文件": row["template_filename"],
            "解体时间": row["disassembly_time"],
            "故障线路": row["fault_line"],
            "故障时间": row["fault_time"],
            "投运时间": row["commissioning_time"],
            "所属线路故障次数": row["line_fault_count"],
            "电缆运行环境": row["cable_environment"],
            "电缆故障原因": row["fault_cause"],
            "生成时间": row["created_at"],
        })
    return {"records": records, "fields": ANALYSIS_FIELDS}


@router.get("/accident-records/export")
async def export_accident_records(role: str = Query(default="user")):
    if role not in {"super_admin", "admin"}:
        raise HTTPException(403, "仅管理员和超管可以导出管理模块数据")
    records = []
    for row in list_accident_metadata():
        records.append({
            "文件名": row["report_filename"],
            "报告标题": row["report_title"],
            "生成账号": row["generated_by"],
            "模板文件": row["template_filename"],
            "解体时间": row["disassembly_time"],
            "故障线路": row["fault_line"],
            "故障时间": row["fault_time"],
            "投运时间": row["commissioning_time"],
            "所属线路故障次数": row["line_fault_count"],
            "电缆运行环境": row["cable_environment"],
            "电缆故障原因": row["fault_cause"],
            "生成时间": row["created_at"],
        })
    content = build_excel_bytes(records)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=accident-records.xlsx"},
    )


@router.post("/import-analysis-report")
async def import_analysis_report(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".docx"):
        raise HTTPException(400, "仅支持 .docx 格式的故障分析报告")
    safe_name = f"analysis_{uuid.uuid4().hex[:8]}_{_safe_docx_filename(file.filename)}"
    filepath = settings.UPLOAD_DIR / safe_name
    content = await file.read()
    if len(content) > settings.MAX_UPLOAD_SIZE:
        raise HTTPException(400, f"文件大小超过限制 ({settings.MAX_UPLOAD_SIZE // 1024 // 1024} MB)")
    filepath.write_bytes(content)

    try:
        text = get_docx_text(filepath)
        metadata = extract_report_metadata(text)
        import_fields = extract_import_fields(text)
        images = extract_docx_images(filepath, settings.UPLOAD_DIR)
    except Exception as e:
        raise HTTPException(400, f"故障分析报告导入失败: {e}")

    return {
        "success": True,
        "filename": safe_name,
        "metadata": metadata,
        "fields": import_fields,
        "images": images,
        "message": f"导入完成，提取到 {len(images)} 张图片",
    }


@router.post("/upload-template", response_model=TemplateUploadResponse)
async def upload_template(file: UploadFile = File(...)):
    """Upload and parse a Word template."""
    original_name = _safe_docx_filename(file.filename or "")

    # Save uploaded file
    safe_name = f"{uuid.uuid4().hex[:8]}_{original_name}"
    filepath = settings.UPLOAD_DIR / safe_name
    content = await file.read()

    if len(content) > settings.MAX_UPLOAD_SIZE:
        raise HTTPException(400, f"文件大小超过限制 ({settings.MAX_UPLOAD_SIZE // 1024 // 1024} MB)")

    filepath.write_bytes(content)

    try:
        structure = parse_template(filepath)
    except Exception as e:
        raise HTTPException(400, f"模板解析失败: {e}")

    return TemplateUploadResponse(
        success=True,
        filename=safe_name,
        structure=structure,
        message=f"模板解析完成，检测到 {len(structure.headings)} 个标题、{len(structure.placeholders)} 个占位符",
    )


@router.post("/generate", response_model=GenerateResponse)
async def generate(
    template_filename: str = Form(...),
    accident_description: str = Form(default=""),
    accident_summary: str = Form(default=""),
    conclusion: str = Form(default=""),
    placeholder_texts: str = Form(default="{}"),
    enabled_placeholders: str = Form(default="[]"),
    extra_images: str = Form(default="[]"),
    imported_images: str = Form(default="[]"),
    imported_extra_images: str = Form(default="[]"),
    progress_id: str = Form(default=""),
    generated_by: str = Form(default="unknown"),
    files: list[UploadFile] = File(default=[]),
):
    """Generate a report from the template and provided information."""
    import json

    template_path = _resolve_template_path(template_filename)

    def update_progress(percent: int, message: str, current: int = 0, total: int = 0, status: str = "running") -> None:
        if not progress_id:
            return
        GENERATION_PROGRESS[progress_id] = {
            "status": status,
            "percent": max(0, min(100, percent)),
            "message": message,
            "current": current,
            "total": total,
        }

    update_progress(3, "正在读取模板")

    # Parse user-provided placeholder texts
    try:
        user_texts: dict[str, str] = json.loads(placeholder_texts)
    except json.JSONDecodeError:
        user_texts = {}

    try:
        enabled_keys = set(json.loads(enabled_placeholders))
    except json.JSONDecodeError:
        enabled_keys = set()

    try:
        extra_image_specs: list[dict] = json.loads(extra_images)
    except json.JSONDecodeError:
        extra_image_specs = []
    try:
        imported_image_specs: list[dict] = json.loads(imported_images)
    except json.JSONDecodeError:
        imported_image_specs = []
    try:
        imported_extra_image_specs: list[dict] = json.loads(imported_extra_images)
    except json.JSONDecodeError:
        imported_extra_image_specs = []

    # Parse template structure
    structure = parse_template(template_path)
    update_progress(10, "正在分析占位符")

    # Collect heading contexts for LLM generation
    heading_contexts = []
    missing_required = []
    figure_topics = []
    for p in structure.placeholders:
        if p.type == "image" and p.key in enabled_keys:
            figure_topics.append(p.label or make_label(p.key) or p.key)
        if p.type == "text" and p.key in enabled_keys and p.requires_user_input:
            if not user_texts.get(p.key, "").strip():
                missing_required.append(p.label or p.key)
            continue
        if p.type == "text" and p.key in enabled_keys:
            heading_contexts.append({
                "placeholder_key": p.key,
                "heading": p.heading_context,
                "heading_level": p.heading_level,
                "label": p.label or p.key,
            })
    for item in extra_image_specs:
        if item.get("hint"):
            figure_topics.append(item["hint"])

    if missing_required:
        raise HTTPException(400, "以下必填占位符需要手动填写: " + "、".join(missing_required))

    # Generate text via DeepSeek
    generated_texts = {}
    if heading_contexts:
        try:
            def on_llm_progress(current: int, total: int, message: str):
                span = 55
                percent = 15 + int(span * (current / total)) if total else 65
                update_progress(percent, message, current, total)

            generated_texts = generate_full_report(
                heading_contexts=heading_contexts,
                accident_description=accident_description,
                accident_summary=accident_summary,
                conclusion=conclusion,
                user_texts=user_texts,
                progress_callback=on_llm_progress,
                figure_topics=figure_topics,
            )
        except Exception as e:
            update_progress(100, f"DeepSeek API 调用失败: {e}", status="failed")
            raise HTTPException(500, f"DeepSeek API 调用失败: {e}")

    # Merge user-provided texts (override generated)
    for key, val in user_texts.items():
        if val.strip():
            generated_texts[key] = val.strip()

    # Save uploaded images
    update_progress(72, "正在保存图片")
    image_paths: dict[str, list[Path]] = {}
    uploaded_file_paths: dict[str, Path] = {}
    for f in files:
        if f.filename:
            img_path = settings.UPLOAD_DIR / f"img_{uuid.uuid4().hex[:8]}_{f.filename}"
            img_path.write_bytes(await f.read())
            key, image_order, original_stem = _parse_uploaded_image_stem(Path(f.filename).stem)
            image_paths.setdefault(key, []).append(img_path)
            uploaded_file_paths[key] = img_path

    # Also check whether a placeholder text value points to an uploaded filename.
    for img_key, img_filename in user_texts.items():
        candidate = settings.UPLOAD_DIR / img_filename
        if candidate.exists():
            image_paths.setdefault(img_key, []).append(candidate)

    for item in imported_image_specs:
        key = item.get("key", "")
        if not key:
            continue
        for filename in item.get("filenames", []):
            candidate = settings.UPLOAD_DIR / Path(filename).name
            if candidate.exists():
                image_paths.setdefault(key, []).append(candidate)

    resolved_extra_images = []
    for item in extra_image_specs:
        file_key = item.get("file_key", "")
        image_path = uploaded_file_paths.get(file_key)
        if not image_path:
            continue
        resolved_extra_images.append({
            "path": image_path,
            "title": item.get("hint", "") or item.get("title", ""),
            "heading": item.get("heading", ""),
        })
    for item in imported_extra_image_specs:
        filename = item.get("filename", "")
        image_path = settings.UPLOAD_DIR / Path(filename).name
        if not image_path.exists():
            continue
        resolved_extra_images.append({
            "path": image_path,
            "title": item.get("title", "") or image_path.stem,
            "heading": item.get("heading", ""),
        })

    update_progress(78, "正在生成图片题注")
    placeholder_lookup = {p.key: p for p in structure.placeholders}
    image_captions: dict[str, str | list[str]] = {}
    for key, paths in image_paths.items():
        placeholder = placeholder_lookup.get(key)
        label = placeholder.label if placeholder else make_label(key)
        image_captions[key] = label or key

    for item in resolved_extra_images:
        item["title"] = make_label(item.get("title", "")) or Path(item["path"]).stem

    report_title = _safe_filename_part(
        _infer_report_title(structure, generated_texts, user_texts, template_path)
    )
    output_filename = f"{datetime.now().strftime('%Y%m%d')}_{report_title}"
    _remove_old_reports_with_title(report_title)

    # Generate report
    try:
        update_progress(82, "正在写入 Word 模板")
        output_path = generate_report(
            template_path=template_path,
            generated_texts=generated_texts,
            image_paths=image_paths,
            image_captions=image_captions,
            enabled_placeholders=enabled_keys,
            extra_images=resolved_extra_images,
            output_filename=output_filename,
        )
    except Exception as e:
        update_progress(100, f"报告生成失败: {e}", status="failed")
        raise HTTPException(500, f"报告生成失败: {e}")

    download_url = f"/api/download/{output_path.name}"
    record_report(
        filename=output_path.name,
        generated_by=generated_by,
        template_filename=template_filename,
        report_title=report_title,
    )
    metadata_source = "\n".join([
        accident_description,
        accident_summary,
        conclusion,
        "\n".join(generated_texts.values()),
    ])
    record_accident_metadata(
        report_filename=output_path.name,
        report_title=report_title,
        generated_by=generated_by,
        template_filename=template_filename,
        metadata=extract_report_metadata(metadata_source),
    )
    update_progress(100, "报告生成完成", status="completed")

    return GenerateResponse(
        success=True,
        output_filename=output_path.name,
        download_url=download_url,
        message="报告生成成功",
    )


@router.get("/download/{filename}")
async def download(filename: str):
    """Download a generated report."""
    filepath = settings.OUTPUT_DIR / filename
    if not filepath.exists():
        raise HTTPException(404, "文件不存在或已过期")

    return FileResponse(
        path=str(filepath),
        filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
