from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class PlaceholderType(str, Enum):
    TEXT = "text"
    IMAGE = "image"


class PlaceholderInfo(BaseModel):
    """Info about a detected placeholder in the template."""
    key: str = Field(description="Placeholder key, e.g. 't线路名称', 'tx报告日期', or 'p电缆外观'")
    full_tag: str = Field(description="Full tag, e.g. '[t线路名称]', '[tx报告日期]', or '[p电缆外观]'")
    type: PlaceholderType
    label: str = Field(default="", description="Human-readable label derived from key")
    heading_context: str = Field(default="", description="Nearest heading text")
    heading_level: int = Field(default=0, description="Heading level (1-3)")
    requires_user_input: bool = Field(default=False, description="True when content must be provided by the user")


class HeadingInfo(BaseModel):
    """Info about a detected heading in the template."""
    text: str
    level: int
    paragraph_index: int
    style_name: str = ""


class TemplateStructure(BaseModel):
    """Parsed structure of a Word template."""
    filename: str
    headings: list[HeadingInfo] = []
    placeholders: list[PlaceholderInfo] = []
    paragraph_count: int = 0


class GenerateRequest(BaseModel):
    """Request to generate a report."""
    template_filename: str
    accident_description: str = Field(default="", description="事故调查报告文本 / 事故经过")
    accident_summary: str = Field(default="", description="简述解体情况")
    conclusion: str = Field(default="", description="结论")
    placeholder_texts: dict[str, str] = Field(default_factory=dict, description="User-provided text for specific placeholders, keyed by placeholder key")
    image_mapping: dict[str, str] = Field(default_factory=dict, description="Mapping from image placeholder key to uploaded image filename")


class GenerateResponse(BaseModel):
    """Response after report generation."""
    success: bool
    output_filename: Optional[str] = None
    download_url: Optional[str] = None
    message: str = ""


class TemplateUploadResponse(BaseModel):
    """Response after template upload and parsing."""
    success: bool
    filename: str
    structure: Optional[TemplateStructure] = None
    message: str = ""
