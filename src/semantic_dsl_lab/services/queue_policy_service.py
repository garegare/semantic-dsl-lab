from semantic_dsl_lab.models.queue_handling import QueueHandlingPolicy, QueueHandlingType


class QueuePolicyService:
    """error_label ごとの queue 処理方針を解決する service。"""

    HANDLING_PRIORITY: dict[QueueHandlingType, int] = {
        "machine": 0,
        "llm_assist": 1,
        "profile_improvement": 2,
        "dictionary_improvement": 2,
        "template_improvement": 2,
        "human_review": 3,
    }

    def __init__(self) -> None:
        self._policies = self._build_default_policies()

    def _build_default_policies(self) -> list[QueueHandlingPolicy]:
        return [
            QueueHandlingPolicy(
                error_label="low_confidence_review",
                handling="machine",
                rationale="confidence 閾値の見直しや再計算で再評価できる。",
                requires_human_approval=False,
            ),
            QueueHandlingPolicy(
                error_label="missing_heading_context",
                handling="machine",
                rationale="heading 補完や block 再解析で補正できる。",
                requires_human_approval=False,
            ),
            QueueHandlingPolicy(
                error_label="needs_previous_reference",
                handling="human_review",
                rationale="どの前文を参照するかは人間確認が必要。",
            ),
            QueueHandlingPolicy(
                error_label="needs_similarity_reference",
                handling="human_review",
                rationale="同様参照の解釈は局所自動化より人間確認を優先する。",
            ),
            QueueHandlingPolicy(
                error_label="ambiguous_note_scope",
                handling="human_review",
                rationale="注記の係り先は人間確認が必要。",
            ),
            QueueHandlingPolicy(
                error_label="experimental_table_template",
                handling="human_review",
                rationale="実験中 template は人間確認前提で扱う。",
            ),
            QueueHandlingPolicy(
                error_label="experimental_template_requires_review",
                handling="human_review",
                rationale="実験中 template の採用結果は人間確認前提とする。",
            ),
            QueueHandlingPolicy(
                error_label="unknown_concept",
                handling="llm_assist",
                rationale="未知概念候補は局所コンテキストだけで補助提案できる。",
                llm_allowed=True,
            ),
            QueueHandlingPolicy(
                error_label="ambiguous_concept",
                handling="llm_assist",
                rationale="概念の曖昧さは局所補助に向く。",
                llm_allowed=True,
            ),
            QueueHandlingPolicy(
                error_label="no_template_match",
                handling="llm_assist",
                rationale="template 候補提案だけを限定情報で補助させる。",
                llm_allowed=True,
            ),
            QueueHandlingPolicy(
                error_label="missing_binding:*",
                handling="llm_assist",
                rationale="不足 binding の補助候補を fragment 局所で出させる。",
                llm_allowed=True,
            ),
            QueueHandlingPolicy(
                error_label="ast_build_failed",
                handling="llm_assist",
                rationale="AST 化失敗は局所原因の切り分け補助に向く。",
                llm_allowed=True,
            ),
            QueueHandlingPolicy(
                error_label="condition clause remained unsplit",
                handling="profile_improvement",
                rationale="split profile の改善候補として集約する。",
            ),
            QueueHandlingPolicy(
                error_label="parallel clause may need split",
                handling="profile_improvement",
                rationale="並列節の split profile 改善候補として集約する。",
            ),
            QueueHandlingPolicy(
                error_label="unresolved_exception_scope",
                handling="profile_improvement",
                rationale="例外句スコープの profile 改善候補に回す。",
            ),
            QueueHandlingPolicy(
                error_label="missing_list_parent_context",
                handling="profile_improvement",
                rationale="親 list 文脈の拾い方を profile 改善候補へ回す。",
            ),
            QueueHandlingPolicy(
                error_label="missing_table_header_context",
                handling="profile_improvement",
                rationale="表 header 文脈補完の改善候補へ回す。",
            ),
            QueueHandlingPolicy(
                error_label="unresolved_concept",
                handling="dictionary_improvement",
                rationale="辞書未整備の可能性が高い。",
            ),
            QueueHandlingPolicy(
                error_label="unknown_term",
                handling="dictionary_improvement",
                rationale="concept / result 辞書候補へ回す。",
            ),
            QueueHandlingPolicy(
                error_label="no_template_match",
                handling="template_improvement",
                rationale="新規 template や既存 template 修正候補に回す。",
            ),
            QueueHandlingPolicy(
                error_label="missing_binding:*",
                handling="template_improvement",
                rationale="template binding 定義の改善候補に回す。",
            ),
            QueueHandlingPolicy(
                error_label="unsupported_rule_pattern",
                handling="template_improvement",
                rationale="rule pattern 未対応は template 改善候補に回す。",
            ),
        ]

    @staticmethod
    def _matches(policy_label: str, error_label: str) -> bool:
        if policy_label.endswith(":*"):
            return error_label.startswith(policy_label[:-1])
        return policy_label == error_label

    def lookup(self, error_label: str) -> list[QueueHandlingPolicy]:
        matched = [
            policy.model_copy()
            for policy in self._policies
            if self._matches(policy.error_label, error_label)
        ]
        if matched:
            return matched
        return [
            QueueHandlingPolicy(
                error_label=error_label,
                handling="human_review",
                rationale="未知 label は安全側で human_review に倒す。",
                requires_human_approval=True,
            )
        ]

    def select_primary_handling(
        self,
        policies: list[QueueHandlingPolicy],
    ) -> QueueHandlingType:
        if not policies:
            return "human_review"
        return max(
            policies,
            key=lambda policy: (
                self.HANDLING_PRIORITY[policy.handling],
                policy.priority,
            ),
        ).handling
