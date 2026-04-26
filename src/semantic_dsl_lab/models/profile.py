from typing import Literal

from pydantic import BaseModel, Field


ProfileAction = Literal["add", "override", "disable"]


class FragmentRule(BaseModel):
    """フラグメント分割や補正の個別ルール。"""
    rule_id: str
    action: ProfileAction
    pattern: str
    effect: str


class BaseProfile(BaseModel):
    """全文書共通の標準分割ルール。"""
    profile_id: str
    profile_type: Literal["base"] = "base"
    rules: list[FragmentRule] = Field(default_factory=list)
    status: str = "approved"
    version: str = "v1"


class DocumentProfile(BaseModel):
    """文書固有の追加・上書きルール。"""
    profile_id: str
    profile_type: Literal["document"] = "document"
    extends: str
    rules: list[FragmentRule] = Field(default_factory=list)
    status: str = "draft"
