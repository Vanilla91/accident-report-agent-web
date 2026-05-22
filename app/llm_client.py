"""DeepSeek API client for generating report text.

Uses OpenAI-compatible chat completions API.
"""
from __future__ import annotations

import re

from openai import APIStatusError, OpenAI
from app.config import settings
from app.placeholder import make_label

SUPPORTED_MODELS = {
    "deepseek-v4-flash",
    "deepseek-v4-pro",
    "deepseek-chat",
    "deepseek-reasoner",
}
DEFAULT_MODEL = "deepseek-v4-flash"


def get_client() -> OpenAI:
    """Create an OpenAI client configured for DeepSeek."""
    return OpenAI(
        api_key=settings.DEEPSEEK_API_KEY,
        base_url=settings.DEEPSEEK_BASE_URL,
    )


def get_model_name() -> str:
    """Return a supported DeepSeek model name, falling back to a safe default."""
    model = settings.DEEPSEEK_MODEL.strip()
    if model in SUPPORTED_MODELS:
        return model
    return DEFAULT_MODEL


def _is_model_not_found(error: APIStatusError) -> bool:
    message = str(error).lower()
    return error.status_code in {400, 404} and any(
        marker in message
        for marker in ("model", "not found", "not exist", "does not exist")
    )


def _create_chat_completion(client: OpenAI, *, model: str, messages: list[dict], **kwargs):
    """Call DeepSeek, retrying with a broadly available model if needed."""
    try:
        return client.chat.completions.create(model=model, messages=messages, **kwargs)
    except APIStatusError as error:
        if model != DEFAULT_MODEL and _is_model_not_found(error):
            return client.chat.completions.create(
                model=DEFAULT_MODEL,
                messages=messages,
                **kwargs,
            )
        raise


def _extract_known_field(label: str, accident_description: str) -> str:
    """Extract deterministic short fields instead of asking the LLM for prose."""
    label = label.strip()
    text = accident_description.strip()
    if not text:
        return ""

    if "设备名称" in label or "故障设备" in label:
        match = re.search(r"故障设备为([^。；;\n]+)", text)
        if match:
            return match.group(1).strip(" ，,。")

    if "线路名称" in label or "线路" == label:
        match = re.search(r"([\u4e00-\u9fa5A-Za-z0-9]+[A-Z]?\d+线)", text)
        if match:
            return match.group(1).strip()

    return ""


def _clean_generated_text(text: str, label: str, heading: str) -> str:
    """Remove markdown and duplicated labels/headings from model output."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    text = re.sub(r"[ \t]{2,}\n", "\n", text)
    text = re.sub(r"^```(?:\w+)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    cleaned_lines: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        stripped = re.sub(r"^#{1,6}\s*", "", stripped)
        stripped = re.sub(r"^\*\*(.+)\*\*$", r"\1", stripped)
        cleaned_lines.append(stripped)

    while cleaned_lines and not cleaned_lines[0]:
        cleaned_lines.pop(0)

    heading_tokens = {label.strip(), heading.strip()}
    while cleaned_lines:
        first = cleaned_lines[0].strip()
        normalized = re.sub(r"^[\d.]+\s*", "", first).strip()
        if first in heading_tokens or normalized in heading_tokens:
            cleaned_lines.pop(0)
            continue
        if label and re.fullmatch(rf".*{re.escape(label)}\s*[:：]?", first):
            cleaned_lines.pop(0)
            continue
        break

    text = "\n".join(cleaned_lines).strip()
    if label:
        text = re.sub(rf"^{re.escape(label)}\s*[:：]\s*", "", text).strip()
    return text


def _scope_guidance(label: str, heading: str) -> str:
    scope = f"{heading} {label}"
    if "故障概况" in scope or "事故概况" in scope or "故障发生过程" in scope or "故障过程" in scope:
        return (
            "故障概况/故障发生过程只描述故障发生时间、线路/设备、跳闸停电影响、抢修定位等基本事实；"
            "不要写解体检查发现、烧熔痕迹、故障原因、施工工艺不良、结论或整改建议。"
        )
    if "解体结论" in scope or ("解体" in scope and "结论" in scope):
        return (
            "解体结论只基于用户提供的解体说明进行适度补充，写成数段正式结论性文字；"
            "不要叙述故障发生经过、抢修过程或故障演进过程；"
            "内容应与报告保留图题对应，围绕各图所示部位归纳解体发现和结论。"
        )
    if "外观" in scope:
        return "外观检查只描述外部可见现象，不要写内部解体细节、原因分析或整改建议。"
    if "原因" in scope or "分析" in scope:
        return "原因分析应聚焦故障机理和依据，不要重复故障概况或图片说明。"
    if "摘要" in scope:
        return "摘要应为一段高度概括文字，不要以“摘要”二字开头。"
    if "关键词" in scope:
        return "关键词只输出关键词本身，用顿号或逗号分隔，不要以“关键词”开头。"
    return ""


def _clean_caption_text(text: str, fallback: str) -> str:
    text = _clean_generated_text(text, "", "")
    text = re.sub(r"^图\s*\d+\s*[:：]?", "", text).strip()
    text = re.sub(r"^图题\s*[:：]\s*", "", text).strip()
    text = re.sub(r"\bp(?=[\u4e00-\u9fff])", "", text).strip()
    text = text.split("\n", 1)[0].strip()
    return make_label(text) or make_label(fallback) or fallback


def generate_image_caption(
    image_label: str,
    heading: str,
    accident_description: str,
    accident_summary: str,
    conclusion: str,
    hint: str = "",
    image_index: int = 1,
    image_total: int = 1,
) -> str:
    """Generate a concise figure caption title without the figure number."""
    clean_label = make_label(image_label)
    clean_hint = make_label(hint)
    fallback = clean_hint or clean_label or "现场照片"
    context_parts = []
    if accident_description:
        context_parts.append(f"事故经过：{accident_description}")
    if accident_summary:
        context_parts.append(f"解体情况：{accident_summary}")
    if conclusion:
        context_parts.append(f"结论：{conclusion}")
    context = "\n".join(context_parts) if context_parts else "无额外事故信息"

    try:
        client = get_client()
        response = _create_chat_completion(
            client,
            model=get_model_name(),
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你是一名事故调查报告编辑。请为报告图片生成简洁、客观、专业的中文图题。"
                        "只输出图题文字，不要输出“图1”、编号、冒号、Markdown或解释。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"图片所属章节：{heading or '未指定'}\n"
                        f"图片占位符/主题：{clean_label or '未指定'}\n"
                        f"用户提示：{clean_hint or '无'}\n"
                        f"同一占位符图片序号：第{image_index}张/共{image_total}张\n"
                        f"{context}\n\n"
                        "请生成一个不超过18个汉字的图题；不要包含字母p、占位符标识、编号或“图”字。"
                    ),
                },
            ],
            temperature=0.2,
            max_tokens=80,
        )
        return _clean_caption_text(response.choices[0].message.content or "", fallback)
    except Exception:
        return fallback


def generate_section_text(
    heading: str,
    heading_level: int,
    placeholder_label: str,
    accident_description: str,
    accident_summary: str,
    conclusion: str,
    user_provided_text: str = "",
    figure_topics: list[str] | None = None,
) -> str:
    """Generate text for a placeholder in a specific section.

    Args:
        heading: The nearest heading text for context.
        heading_level: Heading level (1-3).
        placeholder_label: Human-readable label of the placeholder.
        accident_description: User-provided accident description.
        accident_summary: User-provided summary of the situation.
        conclusion: User-provided conclusion.
        user_provided_text: Optional user-provided text for this placeholder.

    Returns:
        Generated text.
    """
    if user_provided_text.strip():
        return user_provided_text.strip()

    known_field = _extract_known_field(placeholder_label, accident_description)
    if known_field:
        return known_field

    client = get_client()

    system_prompt = (
        "你是一名专业的事故调查报告撰写人员。请根据用户提供的事故信息，"
        "撰写正式、客观、专业的事故调查报告段落。"
        "使用中文撰写。语言应严谨、准确、条理清晰。"
        "只输出要填入占位符的正文。不要输出Markdown，不要输出章节标题，"
        "不要重复模板中已有的字段名、图题、摘要、关键词等前缀。"
    )

    context_parts = []
    if accident_description:
        context_parts.append(f"## 事故经过\n{accident_description}")
    if accident_summary:
        context_parts.append(f"## 解体情况\n{accident_summary}")
    if conclusion:
        context_parts.append(f"## 结论\n{conclusion}")
    if figure_topics:
        context_parts.append("## 保留图题\n" + "\n".join(f"- {topic}" for topic in figure_topics))

    context_text = "\n\n".join(context_parts) if context_parts else "（无额外信息）"

    user_prompt = (
        f"请根据以下事故信息，撰写报告中的「{heading}」章节下「{placeholder_label}」部分的内容。\n\n"
        f"## 章节标题（级别 {heading_level}）\n{heading}\n\n"
        f"## 待填写条目\n{placeholder_label}\n\n"
        f"{context_text}\n\n"
        "要求：\n"
        "1. 只输出占位符内容本身，不要输出标题、编号标题、Markdown符号或解释。\n"
        "2. 如果该占位符是名称、编号、日期、人员等短字段，只输出短值，不要扩写成段落。\n"
        "3. 如果模板字段名已经存在，不要在答案开头重复字段名。\n"
        "4. 严格围绕待填写条目的语义生成，不要把其他章节内容混入本字段。\n"
        "5. 如果提供了保留图题，涉及解体或检查类内容时应与这些图题代表的部位相对应。\n"
        f"{_scope_guidance(placeholder_label, heading)}\n\n"
        f"请直接输出该部分的内容正文："
    )

    response = _create_chat_completion(
        client,
        model=get_model_name(),
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.3,
        max_tokens=2048,
    )

    return _clean_generated_text(
        response.choices[0].message.content or "",
        placeholder_label,
        heading,
    )


def generate_full_report(
    heading_contexts: list[dict],
    accident_description: str,
    accident_summary: str,
    conclusion: str,
    user_texts: dict[str, str],
    progress_callback=None,
    figure_topics: list[str] | None = None,
) -> dict[str, str]:
    """Generate text for all text placeholders.

    Args:
        heading_contexts: List of dicts with keys: placeholder_key, heading, heading_level, label.
        accident_description: User-provided description.
        accident_summary: User-provided summary.
        conclusion: User-provided conclusion.
        user_texts: Dict of placeholder_key -> user-provided text override.

    Returns:
        Dict mapping placeholder_key -> generated text.
    """
    results: dict[str, str] = {}

    total = len(heading_contexts)
    for index, ctx in enumerate(heading_contexts, start=1):
        key = ctx["placeholder_key"]
        label = ctx.get("label", key)
        if progress_callback:
            progress_callback(index - 1, total, f"正在编写：{label}")
        # Use user-provided text if available
        if key in user_texts and user_texts[key].strip():
            results[key] = user_texts[key].strip()
            if progress_callback:
                progress_callback(index, total, f"已完成：{label}")
            continue

        try:
            text = generate_section_text(
                heading=ctx.get("heading", ""),
                heading_level=ctx.get("heading_level", 1),
                placeholder_label=ctx.get("label", key),
                accident_description=accident_description,
                accident_summary=accident_summary,
                conclusion=conclusion,
                user_provided_text=user_texts.get(key, ""),
                figure_topics=figure_topics,
            )
            results[key] = text
        except Exception as e:
            results[key] = f"[生成失败: {e}]"
        if progress_callback:
            progress_callback(index, total, f"已完成：{label}")

    return results
