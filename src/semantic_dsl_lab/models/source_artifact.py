from typing import Literal

from pydantic import BaseModel, Field

SourceFormat = Literal[
    "plain_text",
    "markdown",
    "docx",
    "xlsx",
    "pptx",
    "pdf",
    "image",
    "unknown",
]


class SourceArtifact(BaseModel):
    """取り込み対象の入力 artifact。"""

    artifact_id: str
    source_ref: str
    format: SourceFormat = "unknown"
    text: str = ""
    path: str | None = None
    mime_type: str | None = None
    checksum: str | None = None
    artifact_revision: int = 1
    metadata: dict[str, str] = Field(default_factory=dict)
