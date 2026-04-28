from typing import Literal

from pydantic import BaseModel, Field

NormalizationTarget = Literal["concept", "result"]


class NormalizationEntry(BaseModel):
    """rule-based 正規化辞書の 1 エントリ。"""

    canonical: str
    variants: list[str] = Field(default_factory=list)
    targets: list[NormalizationTarget] = Field(default_factory=lambda: ["concept"])
