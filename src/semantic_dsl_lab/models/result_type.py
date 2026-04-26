from pydantic import BaseModel, Field


class ResultType(BaseModel):
    """成功・失敗などの汎用結果語。"""

    result_id: str
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    status: str = "approved"
