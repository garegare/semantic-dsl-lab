from typing import Literal

from pydantic import BaseModel, Field

QueueHandlingType = Literal[
    "machine",
    "human_review",
    "llm_assist",
    "profile_improvement",
    "dictionary_improvement",
    "template_improvement",
]


class QueueHandlingPolicy(BaseModel):
    """error_label から導く queue 処理方針。"""

    error_label: str
    handling: QueueHandlingType
    priority: int = 100
    rationale: str = ""
    llm_allowed: bool = False
    requires_human_approval: bool = True


class QueueHandlingPlan(BaseModel):
    """queue item ごとの次アクション計画。"""

    queue_id: str
    queue_type: str
    analysis_fragment_id: str
    source_text: str
    handling: QueueHandlingType
    reasons: list[str] = Field(default_factory=list)
    policies: list[QueueHandlingPolicy] = Field(default_factory=list)
    llm_allowed: bool = False
    requires_human_approval: bool = True
    summary: str = ""


class LlmAssistPayload(BaseModel):
    """限定コンテキストだけを載せる LLM 補助入力。"""

    queue_id: str
    analysis_fragment_id: str
    source_text: str
    heading_path: list[str] = Field(default_factory=list)
    previous_fragment_text: str | None = None
    next_fragment_text: str | None = None
    error_labels: list[str] = Field(default_factory=list)
    candidate_slots: list[str] = Field(default_factory=list)
    question: str
