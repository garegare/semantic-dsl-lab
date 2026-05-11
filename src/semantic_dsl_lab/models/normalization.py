from typing import Literal

from pydantic import BaseModel, Field

NormalizationTarget = Literal["concept", "result", "template", "profile", "extract"]
NormalizationType = Literal["entity", "action", "event", "result", "phrase"]
NormalizationForm = Literal["canonical", "action", "result"]
SurfaceNormalizationKind = Literal["action", "result"]


class NormalizationCluster(BaseModel):
    """cross-layer 名寄せに使う正規化 cluster。"""

    cluster_id: str
    canonical: str
    aliases: list[str] = Field(default_factory=list)
    targets: list[NormalizationTarget] = Field(default_factory=list)
    cluster_type: NormalizationType | None = None
    action_canonical: str | None = None
    result_canonical: str | None = None
    related_clusters: list[str] = Field(default_factory=list)


class SurfaceNormalizationRule(BaseModel):
    surface: str
    normalized: str
    kind: SurfaceNormalizationKind
